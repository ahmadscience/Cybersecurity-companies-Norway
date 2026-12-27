/* Progressive enhancement: without this file the page is still a complete set of
   ordered tables. This sorts, filters and reveals what is already in the DOM. */
(() => {
  "use strict";

  const byId = (id) => document.getElementById(id);
  const chips = document.querySelectorAll(".chip-filter");
  const headers = document.querySelectorAll("thead th");

  /* The build writes rows in list order, each followed by its detail row. */
  const groups = [...document.querySelectorAll(".tier")].map((section) => ({
    section,
    tbody: section.querySelector("tbody"),
    rows: [...section.querySelectorAll(".data-row")].map((row) => {
      const detail = row.nextElementSibling;
      const { services, cities, employees } = row.dataset;
      const text = (index) => row.cells[index].textContent.trim();
      return {
        row, detail,
        button: row.querySelector(".expand"),
        services: services.split(" "),
        cities: cities.split("|"),
        search: `${row.textContent} ${detail.textContent}`.toLowerCase(),
        sort: {
          name: row.querySelector(".expand").textContent,
          location: cities,
          services: services ? services.split(" ").length : 0,
          employees: Number(employees || -1),
          org: text(4),
          checked: text(5)
        }
      };
    })
  }));
  const allRows = groups.flatMap(({ rows }) => rows);

  const inputs = {
    search: byId("search"), city: byId("city"), service: byId("service"), verification: byId("verification")
  };
  let section = "";
  let sort = { key: "name", direction: 1 };

  function applySort() {
    const { key, direction } = sort;
    groups.forEach(({ tbody, rows }) => {
      const sorted = [...rows].sort((a, b) => {
        const [x, y] = [a.sort[key], b.sort[key]];
        return direction * (typeof x === "string" ? x.localeCompare(y, "nb") : x - y);
      });
      tbody.append(...sorted.flatMap(({ row, detail }) => [row, detail]));
    });
    headers.forEach((th) => {
      if (th.dataset.key === key) th.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
  }

  const isOpen = (button) => button.getAttribute("aria-expanded") === "true";

  function applyFilters() {
    const terms = inputs.search.value.toLowerCase().split(/\s+/);
    const city = inputs.city.value;
    const service = inputs.service.value;
    const verification = inputs.verification.value;
    let shown = 0;
    groups.forEach((group) => {
      let visibleInGroup = 0;
      group.rows.forEach((entry) => {
        const { row, detail, button, services, cities, search } = entry;
        const visible = (!section || row.dataset.section === section)
          && (!city || cities.includes(city))
          && (!service || services.includes(service))
          && (!verification || row.dataset.verification === verification)
          && terms.every((term) => search.includes(term));
        row.classList.toggle("is-hidden", !visible);
        detail.classList.toggle("is-hidden", !visible || !isOpen(button));
        visibleInGroup += visible;
      });
      group.section.classList.toggle("is-hidden", visibleInGroup === 0);
      shown += visibleInGroup;
    });
    byId("result-count").textContent = `showing ${shown} of ${allRows.length} companies`;
  }

  function selectSection(value) {
    section = value;
    chips.forEach((chip) => {
      const active = chip.dataset.value === value;
      chip.classList.toggle("is-active", active);
      chip.setAttribute("aria-pressed", String(active));
    });
    applyFilters();
  }

  function toggle({ button, detail }, open) {
    button.setAttribute("aria-expanded", String(open));
    detail.classList.toggle("is-hidden", !open);
  }

  chips.forEach((chip) => chip.addEventListener("click", () => selectSection(chip.dataset.value)));
  Object.values(inputs).forEach((input) => input.addEventListener("input", applyFilters));
  allRows.forEach((entry) => entry.button.addEventListener("click", () => toggle(entry, !isOpen(entry.button))));

  headers.forEach((th) => {
    th.querySelector(".sort").addEventListener("click", () => {
      const { key } = th.dataset;
      const first = ["services", "employees", "checked"].includes(key) ? -1 : 1;
      sort = { key, direction: sort.key === key ? -sort.direction : first };
      applySort();
    });
  });

  function reset() {
    Object.values(inputs).forEach((input) => { input.value = ""; });
    sort = { key: "name", direction: 1 };
    applySort();
    selectSection("");
  }
  byId("reset").addEventListener("click", reset);

  /* The other directory links straight to a company: open that row. */
  function openLinked() {
    const linked = allRows.find(({ row }) => row.id === location.hash.slice(1));
    if (!linked) return;
    reset();
    toggle(linked, true);
    linked.row.scrollIntoView();
  }
  window.addEventListener("hashchange", openLinked);

  const PALETTES = ["paper", "phosphor", "amber", "ice"];
  const paletteButton = byId("palette-toggle");
  let palette = 0;
  try {
    palette = Math.max(0, PALETTES.indexOf(localStorage.getItem("palette")));
  } catch { /* private mode */ }

  function applyPalette() {
    document.documentElement.dataset.palette = PALETTES[palette];
    paletteButton.textContent = `palette: ${PALETTES[palette]}`;
  }
  paletteButton.addEventListener("click", () => {
    palette = (palette + 1) % PALETTES.length;
    try { localStorage.setItem("palette", PALETTES[palette]); } catch { /* private mode */ }
    applyPalette();
  });

  applyPalette();
  applySort();
  applyFilters();
  openLinked();
})();
