/* SSS - Rodar um script (tickets/catalog): arvore expansivel por Grupo > Categoria > Etapa,
 * filtro rapido por situacao, busca textual com auto-expansao e preservacao do estado manual.
 */
(function () {
  'use strict';

  var SSS = window.SSS;
  var dom = SSS.dom;
  var STORAGE_PREFIX = 'sss_catalog_open_nodes:';

  function normalize(text) {
    return String(text || '').toLowerCase().replace(/^\s+|\s+$/g, '');
  }

  function storageKey() {
    var path = (window.location && window.location.pathname) ? window.location.pathname : '';
    return STORAGE_PREFIX + path;
  }

  function loadOpenState() {
    try {
      var raw = window.sessionStorage ? window.sessionStorage.getItem(storageKey()) : null;
      if (!raw) {
        return {};
      }
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (e) {
      return {};
    }
  }

  function saveOpenState(state) {
    try {
      if (window.sessionStorage) {
        window.sessionStorage.setItem(storageKey(), JSON.stringify(state));
      }
    } catch (e) {
      // sessionStorage indisponivel em contexto restrito: segue apenas em memoria.
    }
  }

  function directPart(node, selector) {
    var found = node.querySelector(selector);
    if (found && found.closest('[data-tree-node]') === node) {
      return found;
    }
    return null;
  }

  function setNodeExpanded(node, expanded) {
    var btn = directPart(node, '[data-action="toggleNode"]');
    var body = directPart(node, '[data-tree-body]');
    if (btn) {
      btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    }
    if (body) {
      body.hidden = !expanded;
    }
  }

  SSS.component('catalogTree', function (root) {
    var termInput = dom.ref(root, 'searchTerm');
    var statusSelect = dom.ref(root, 'statusFilter');
    var noResult = dom.ref(root, 'noResult');
    var manualOpen = loadOpenState();

    function hasActiveFilter() {
      var term = termInput ? normalize(termInput.value) : '';
      var status = statusSelect ? String(statusSelect.value || '') : '';
      return term !== '' || status !== '';
    }

    function updateNodeCountsAndVisibility(node, filterActive) {
      var cards = node.querySelectorAll('li.sss-card-routine');
      var visible = 0;
      var countsByStatus = {};
      var i;
      var card;
      var st;
      var header;
      var countEl;
      var pills;
      var p;
      var pStatus;
      var pCount;
      var qty;

      for (i = 0; i < cards.length; i++) {
        card = cards[i];
        if (!card.hidden) {
          visible++;
          st = card.getAttribute('data-status') || 'NONE';
          countsByStatus[st] = (countsByStatus[st] || 0) + 1;
        }
      }

      node.hidden = visible === 0;
      header = directPart(node, '[data-action="toggleNode"]');
      if (header) {
        countEl = header.querySelector('[data-part="count"]');
        if (countEl) {
          dom.setText(countEl, visible + (visible === 1 ? ' rotina' : ' rotinas'));
        }
        pills = header.querySelectorAll('[data-summary-status]');
        for (p = 0; p < pills.length; p++) {
          pStatus = pills[p].getAttribute('data-summary-status');
          qty = countsByStatus[pStatus] || 0;
          dom.show(pills[p], qty > 0);
          if (qty > 0) {
            pCount = pills[p].querySelector('[data-part="statusCount"]');
            if (pCount) {
              dom.setText(pCount, qty);
            }
          }
        }
      }

      if (filterActive) {
        setNodeExpanded(node, visible > 0);
      } else {
        setNodeExpanded(node, !!manualOpen[node.getAttribute('data-node-key') || '']);
      }
      return visible;
    }

    function applyFilters() {
      var term = termInput ? normalize(termInput.value) : '';
      var status = statusSelect ? String(statusSelect.value || '') : '';
      var filterActive = term !== '' || status !== '';
      var cards = root.querySelectorAll('li.sss-card-routine');
      var visibleTotal = 0;
      var i;
      var card;
      var matchTerm;
      var matchStatus;
      var nodes;
      var n;

      for (i = 0; i < cards.length; i++) {
        card = cards[i];
        matchTerm = term === '' || (card.getAttribute('data-search') || '').indexOf(term) !== -1;
        matchStatus = status === '' || (card.getAttribute('data-status') || 'NONE') === status;
        card.hidden = !(matchTerm && matchStatus);
        if (!card.hidden) {
          visibleTotal++;
        }
      }

      nodes = root.querySelectorAll('[data-tree-node]');
      for (n = 0; n < nodes.length; n++) {
        updateNodeCountsAndVisibility(nodes[n], filterActive);
      }
      dom.show(noResult, visibleTotal === 0);
    }

    dom.on(root, 'input', 'filter', applyFilters);
    dom.on(root, 'change', 'filterStatus', applyFilters);

    dom.on(root, 'click', 'toggleNode', function (_evt, btn) {
      var node = btn.closest('[data-tree-node]');
      var body = node ? directPart(node, '[data-tree-body]') : null;
      var nextOpen;
      var key;
      if (!node || !body) {
        return;
      }
      nextOpen = body.hidden;
      setNodeExpanded(node, nextOpen);
      if (!hasActiveFilter()) {
        key = node.getAttribute('data-node-key') || '';
        if (nextOpen) {
          manualOpen[key] = true;
        } else {
          delete manualOpen[key];
        }
        saveOpenState(manualOpen);
      }
    });

    dom.on(root, 'click', 'expandAll', function () {
      var nodes = root.querySelectorAll('[data-tree-node]');
      var filterActive = hasActiveFilter();
      var i;
      var key;
      for (i = 0; i < nodes.length; i++) {
        if (!nodes[i].hidden) {
          setNodeExpanded(nodes[i], true);
        }
        if (!filterActive) {
          key = nodes[i].getAttribute('data-node-key') || '';
          if (key) {
            manualOpen[key] = true;
          }
        }
      }
      if (!filterActive) {
        saveOpenState(manualOpen);
      }
    });

    dom.on(root, 'click', 'collapseAll', function () {
      var nodes = root.querySelectorAll('[data-tree-node]');
      var filterActive = hasActiveFilter();
      var i;
      var key;
      for (i = 0; i < nodes.length; i++) {
        setNodeExpanded(nodes[i], false);
        if (!filterActive) {
          key = nodes[i].getAttribute('data-node-key') || '';
          delete manualOpen[key];
        }
      }
      if (!filterActive) {
        saveOpenState(manualOpen);
      }
    });

    // Restaura estado manual salvo na sessao ao abrir/recarregar a tela.
    applyFilters();
  });
}());
