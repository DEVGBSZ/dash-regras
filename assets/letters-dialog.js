(() => {
  const normalize = (value) => (value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  function filterLetters() {
    const dialog = document.getElementById("letters-dialog");
    if (!dialog) return;
    const query = normalize(document.getElementById("letters-dialog-search")?.value.trim());
    const category = normalize(document.getElementById("letters-dialog-category")?.value);
    const digits = query.replace(/\D/g, "");
    const numericQuery = digits.length > 0 && /^[\d\s./-]+$/.test(query);
    const cards = dialog.querySelectorAll("#letters-dialog-body .letter-window-card");
    const hasCategoryData = Array.from(cards).some((card) => normalize(card.dataset.letterCategory));
    let matches = 0;
    cards.forEach((card) => {
      const title = normalize(card.dataset.letterTitle);
      const key = normalize(card.dataset.letterKey);
      const process = normalize(card.dataset.letterProcess);
      const cardCategory = normalize(card.dataset.letterCategory);
      const found = !query || title.includes(query) || key.includes(query) || process.includes(query) ||
        (numericQuery && process.replace(/\D/g, "").includes(digits));
      const visible = found && (!category || cardCategory === category);
      card.hidden = !visible;
      if (visible) matches += 1;
    });
    const count = dialog.querySelector("#letters-dialog-count");
    if (count) count.textContent = query || category ? `${matches} de ${cards.length} cartas` : `${cards.length} cartas`;
    const empty = dialog.querySelector("#letters-dialog-empty");
    if (empty) {
      empty.textContent = category && !hasCategoryData
        ? "O campo Tipo não veio na última sincronização. Selecione Tipo no conector Appfire e atualize os dados."
        : "Nenhuma carta encontrada para esta pesquisa ou tipo.";
      empty.hidden = (!query && !category) || matches > 0 || cards.length === 0;
    }
  }

  function watchLetters() {
    const body = document.getElementById("letters-dialog-body");
    if (body) new MutationObserver(filterLetters).observe(body, {childList: true});
  }

  document.addEventListener("click", (event) => {
    const dialog = document.getElementById("letters-dialog");
    if (!dialog) return;

    if (event.target.closest("#letters-open, #general-letters-open")) {
      event.preventDefault();
      if (!dialog.open) dialog.showModal();
      return;
    }

    if (event.target.closest("#letters-dialog-close")) {
      event.preventDefault();
      dialog.close();
    }
  });

  document.addEventListener("cancel", (event) => {
    if (event.target.id === "letters-dialog") event.target.close();
  });

  document.addEventListener("input", (event) => {
    if (event.target.id === "letters-dialog-search") filterLetters();
  });

  document.addEventListener("change", (event) => {
    if (event.target.id === "letters-dialog-category") filterLetters();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", watchLetters, {once: true});
  } else {
    watchLetters();
  }
})();
