(() => {
  const normalize = (value) => (value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  function filterLetters() {
    const dialog = document.getElementById("letters-dialog");
    if (!dialog) return;
    const query = normalize(document.getElementById("letters-dialog-search")?.value.trim());
    const digits = query.replace(/\D/g, "");
    const numericQuery = digits.length > 0 && /^[\d\s./-]+$/.test(query);
    const cards = dialog.querySelectorAll("#letters-dialog-body .letter-window-card");
    let matches = 0;
    cards.forEach((card) => {
      const title = normalize(card.dataset.letterTitle);
      const key = normalize(card.dataset.letterKey);
      const process = normalize(card.dataset.letterProcess);
      const found = !query || title.includes(query) || key.includes(query) || process.includes(query) ||
        (numericQuery && process.replace(/\D/g, "").includes(digits));
      card.hidden = !found;
      if (found) matches += 1;
    });
    const count = dialog.querySelector("#letters-dialog-count");
    if (count) count.textContent = query ? `${matches} de ${cards.length} cartas` : `${cards.length} cartas`;
    const empty = dialog.querySelector("#letters-dialog-empty");
    if (empty) empty.hidden = !query || matches > 0 || cards.length === 0;
  }

  function watchLetters() {
    const body = document.getElementById("letters-dialog-body");
    if (body) new MutationObserver(filterLetters).observe(body, {childList: true});
  }

  document.addEventListener("click", (event) => {
    const dialog = document.getElementById("letters-dialog");
    if (!dialog) return;

    if (event.target.closest("#letters-open")) {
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

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", watchLetters, {once: true});
  } else {
    watchLetters();
  }
})();
