// Seleção em lote (tela de vídeos), busca na transcrição e avisos.

(() => {
  // ---------- seleção em lote ----------
  const selected = new Set();
  const bulkIds = document.getElementById("bulk-ids");
  const selCount = document.getElementById("sel-count");
  const bulkProcess = document.getElementById("bulk-process");

  function renderSelection() {
    if (!bulkIds) return;
    bulkIds.replaceChildren(
      ...[...selected].map((id) => Object.assign(document.createElement("input"), { type: "hidden", name: "ids", value: id }))
    );
    selCount.textContent = selected.size;
    bulkProcess.disabled = selected.size === 0;
    const bulkAnalyze = document.getElementById("bulk-analyze");
    if (bulkAnalyze) bulkAnalyze.disabled = selected.size === 0;
    const boxes = [...document.querySelectorAll("#videos-table input.sel")];
    boxes.forEach((b) => (b.checked = selected.has(b.value)));
    const pageBox = document.getElementById("select-page");
    if (pageBox) pageBox.checked = boxes.length > 0 && boxes.every((b) => b.checked);
  }

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("#videos-table input.sel")) {
      t.checked ? selected.add(t.value) : selected.delete(t.value);
      renderSelection();
    } else if (t.id === "select-page") {
      document.querySelectorAll("#videos-table input.sel").forEach((b) => {
        t.checked ? selected.add(b.value) : selected.delete(b.value);
      });
      renderSelection();
    }
  });

  document.getElementById("bulk-clear")?.addEventListener("click", () => {
    selected.clear();
    renderSelection();
  });

  document.body.addEventListener("selectionProcessed", () => {
    selected.clear();
    renderSelection();
  });

  // a tabela é recarregada pelo HTMX; reaplica as marcações
  document.body.addEventListener("htmx:afterSwap", (e) => {
    if (e.detail.target.id === "videos-table" || e.detail.elt?.id === "videos-table") renderSelection();
  });

  // atalhos de status acima dos filtros
  document.querySelectorAll("[data-quick-status]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const value = btn.dataset.quickStatus;
      const form = document.getElementById("filters");
      form.querySelectorAll("input[name=status]").forEach((c) => (c.checked = c.value === value));
      htmx.trigger(form, "change");
    });
  });

  // ---------- avisos ----------
  document.body.addEventListener("htmx:afterSwap", (e) => {
    if (e.detail.target.id !== "flash") return;
    const flash = e.detail.target.querySelector("[data-flash]");
    if (flash) setTimeout(() => flash.remove(), 6000);
  });

  // respostas de erro (ex.: 409) também devem aparecer no aviso
  document.body.addEventListener("htmx:beforeSwap", (e) => {
    if (e.detail.xhr.status === 409) {
      e.detail.shouldSwap = true;
      e.detail.isError = false;
    }
  });

  // ---------- player da revisão: [mm:ss] leva o vídeo embutido até o trecho ----------
  document.addEventListener("click", (e) => {
    const link = e.target.closest("[data-seek]");
    const player = document.getElementById("player");
    if (!link || !player || e.ctrlKey || e.metaKey || e.shiftKey) return; // com Ctrl, abre no YouTube
    e.preventDefault();
    const send = (func, args = []) =>
      player.contentWindow.postMessage(JSON.stringify({ event: "command", func, args }), "*");
    send("seekTo", [Number(link.dataset.seek), true]);
    send("playVideo");
    player.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });

  // ---------- tabelas ordenáveis (clique no cabeçalho) ----------
  document.addEventListener("click", (e) => {
    const th = e.target.closest("table[data-sortable] th[data-sort]");
    if (!th) return;
    const table = th.closest("table");
    const index = [...th.parentElement.children].indexOf(th);
    const asc = th.dataset.dir !== "asc";
    table.querySelectorAll("th[data-sort]").forEach((h) => delete h.dataset.dir);
    th.dataset.dir = asc ? "asc" : "desc";
    const value = (row) => {
      const cell = row.children[index];
      return cell.dataset.value ?? cell.textContent.trim().toLowerCase();
    };
    const rows = [...table.tBodies[0].rows];
    rows.sort((a, b) => {
      const [x, y] = [value(a), value(b)];
      const cmp = !isNaN(x) && !isNaN(y) && x !== "" && y !== "" ? x - y : String(x).localeCompare(String(y), "pt-BR");
      return asc ? cmp : -cmp;
    });
    table.tBodies[0].append(...rows);
  });

  // ---------- busca na transcrição ----------
  const search = document.getElementById("transcript-search");
  if (search) {
    const onlyMatches = document.getElementById("transcript-only-matches");
    const count = document.getElementById("transcript-count");
    const items = [...document.querySelectorAll("#transcript [data-segment]")].map((li) => {
      const span = li.querySelector("[data-text]");
      const text = span.textContent;
      return { li, span, text, norm: normalize(text) };
    });

    // sem acentos e minúsculo, preservando o comprimento para mapear os índices
    function normalize(s) {
      return [...s]
        .map((ch) => {
          const n = ch.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
          return n.length === 1 ? n : ch.toLowerCase();
        })
        .join("");
    }

    function escapeHtml(s) {
      return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
    }

    function apply() {
      const q = normalize(search.value.trim());
      let total = 0;
      for (const it of items) {
        if (!q) {
          it.span.textContent = it.text;
          it.li.hidden = false;
          continue;
        }
        let html = "";
        let pos = 0;
        let hits = 0;
        let i = it.norm.indexOf(q);
        while (i !== -1) {
          html += escapeHtml(it.text.slice(pos, i)) + "<mark class='bg-amber-200 rounded px-0.5'>" + escapeHtml(it.text.slice(i, i + q.length)) + "</mark>";
          pos = i + q.length;
          hits++;
          i = it.norm.indexOf(q, pos);
        }
        html += escapeHtml(it.text.slice(pos));
        it.span.innerHTML = html;
        it.li.hidden = onlyMatches.checked && hits === 0;
        total += hits;
      }
      count.textContent = q ? `${total} resultado(s)` : "";
    }

    let timer;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(apply, 150);
    });
    onlyMatches.addEventListener("change", apply);
  }
})();
