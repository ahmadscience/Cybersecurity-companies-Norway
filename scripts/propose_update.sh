#!/usr/bin/env bash
# Turn the result of a scheduled data check into something a person can review.
#
#   scripts/propose_update.sh "Title" report.txt
#
# Changed data becomes a pull request. If GitHub does not let workflows open
# one, or if only a warning was found, it becomes an issue. No news, no noise.
set -euo pipefail

title=$1
report=$2
findings=$(grep -E '^(DIFF|ALERT|ERROR|copied:|only here:)' "$report" || true)
if [ -z "$(git status --porcelain -- data/companies)" ] &&
   ! grep -qE '^(ALERT|ERROR|only here:)' <<<"$findings"; then
  echo "nothing to review"
  exit 0
fi

# One open proposal at a time. Whatever is skipped now is found again next time.
for kind in pr issue; do
  open=$(gh "$kind" list --state open --limit 200 --json title,url |
    jq -r --arg title "$title" 'map(select(.title == $title))[0].url // empty')
  if [ -n "$open" ]; then
    echo "still waiting for review: $open"
    exit 0
  fi
done

python3 scripts/build.py
validation=$(python3 scripts/validate.py || true)
trap 'rm -f body.md' EXIT
cat > body.md <<BODY
Found by the scheduled registry check. Please review before merging.

- \`DIFF\` and \`copied\` lines are changes to the data.
- \`ALERT\` means that a company was deleted, is bankrupt or is closing. Decide what the row should say.
- \`ERROR\` means that the registry did not answer for that company.
- \`only here\` means that a company was removed from the full list.

~~~~text
$findings
~~~~

Validation:

~~~~text
$validation
~~~~
BODY

if [ -z "$(git status --porcelain -- data/companies)" ]; then
  gh issue create --title "$title" --body-file body.md
  exit 0
fi

branch="registry-$(date +%F)-${GITHUB_RUN_ID:-local}"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git switch -c "$branch"
git add data/companies README.md site export
git commit -m "$title"
git push origin "$branch"

if ! gh pr create --base main --head "$branch" --title "$title" --body-file body.md; then
  printf '\nThe changes are ready: https://github.com/%s/compare/main...%s?expand=1\n' \
    "$GITHUB_REPOSITORY" "$branch" >> body.md
  gh issue create --title "$title" --body-file body.md
fi
