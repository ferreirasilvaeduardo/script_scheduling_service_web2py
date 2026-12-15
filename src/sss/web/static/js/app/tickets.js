/* SSS - lista de tickets: atualizacao automatica configuravel (combo), manual e ordenacao
 * interativa por clique nos cabecalhos das colunas.
 * O fragmento (tickets/index.load) e renderizado e escapado pelo servidor, que reaplica os mesmos
 * guardas da pagina; aqui so se troca o no (SSS.dom.replaceFragment) mantendo a ordenacao ativa.
 */
(function () {
  'use strict';

  var SSS = window.SSS;
  var dom = SSS.dom;
  var ALLOWED_INTERVALS = { 3: 1, 5: 1, 10: 1, 30: 1, 60: 1, 120: 1, 180: 1 };
  var FRAGMENT_SELECTOR = '[data-sss-fragment="tickets"]';

  function parseInterval(value) {
    var sec = parseInt(value, 10);
    return ALLOWED_INTERVALS[sec] ? sec : 0;
  }

  function compareSortValues(a, b, type, dir, da, db) {
    var aEmpty = a === '';
    var bEmpty = b === '';
    var cmp = 0;
    var na;
    var nb;

    if (aEmpty && bEmpty) {
      return da - db;
    }
    if (aEmpty) {
      return 1;
    }
    if (bEmpty) {
      return -1;
    }

    if (type === 'number') {
      na = Number(a);
      nb = Number(b);
      cmp = na < nb ? -1 : (na > nb ? 1 : 0);
    } else if (type === 'date') {
      cmp = a < b ? -1 : (a > b ? 1 : 0);
    } else {
      cmp = a.localeCompare(b, 'pt-BR', { sensitivity: 'base' });
    }
    if (dir === 'desc') {
      cmp = -cmp;
    }
    return cmp !== 0 ? cmp : (da - db);
  }

  SSS.component('ticketsRefresh', function (root) {
    var select = dom.ref(root, 'interval');
    var badge = dom.ref(root, 'badge');
    var refreshNow = dom.ref(root, 'refreshNow');
    var status = dom.ref(root, 'status');
    var resetSortBtn = dom.ref(root, 'resetSort');
    var sortStatus = dom.ref(root, 'sortStatus');
    var intervalSec = 0;
    var loading = false;
    var skippedWhileHidden = false;
    var last = '';
    var timer = null;
    // Incrementada ao desligar ou trocar o intervalo: respostas antigas sao descartadas.
    var generation = 0;
    var sortState = { col: null, type: null, dir: null, label: '' };

    function clearTimer() {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    }

    function renderSortUi(container) {
      var active = sortState.col !== null;
      var buttons = container ? container.querySelectorAll('[data-action="sortColumn"]') : [];
      var notice = container ? container.querySelector('[data-sort-page-notice]') : null;
      var isMultiPage = container ? container.getAttribute('data-multi-page') === '1' : false;
      var i;
      var btn;
      var th;
      var indicator;
      var colIdx;
      var ariaVal;

      for (i = 0; i < buttons.length; i++) {
        btn = buttons[i];
        th = btn.closest('th');
        indicator = btn.querySelector('.sss-sort-indicator');
        colIdx = parseInt(btn.getAttribute('data-sort-col'), 10);
        if (active && colIdx === sortState.col) {
          ariaVal = sortState.dir === 'asc' ? 'ascending' : 'descending';
          if (indicator) {
            dom.setText(indicator, sortState.dir === 'asc' ? '▲' : '▼');
          }
        } else {
          ariaVal = 'none';
          if (indicator) {
            dom.setText(indicator, '↕');
          }
        }
        if (th) {
          th.setAttribute('aria-sort', ariaVal);
        }
      }

      if (resetSortBtn) {
        dom.show(resetSortBtn, active);
      }
      if (sortStatus) {
        dom.setText(
          sortStatus,
          active
            ? 'Ordenado por ' + sortState.label + ' (' + (sortState.dir === 'asc' ? 'crescente' : 'decrescente') + ').'
            : ''
        );
      }
      if (notice) {
        dom.show(notice, active && isMultiPage);
      }
    }

    function applySort(container) {
      var tbody;
      var rows;
      var arr;
      var frag;
      var i;

      renderSortUi(container);
      if (!container) {
        return;
      }
      tbody = container.querySelector('tbody');
      if (!tbody) {
        return;
      }
      rows = tbody.querySelectorAll('tr[data-ticket-row]');
      if (!rows.length) {
        return;
      }
      arr = [];
      for (i = 0; i < rows.length; i++) {
        arr.push(rows[i]);
      }

      arr.sort(function (ra, rb) {
        var da = parseInt(ra.getAttribute('data-default-order') || '0', 10);
        var db = parseInt(rb.getAttribute('data-default-order') || '0', 10);
        var ca;
        var cb;
        var va;
        var vb;
        if (sortState.col === null) {
          return da - db;
        }
        ca = ra.cells[sortState.col];
        cb = rb.cells[sortState.col];
        va = ca ? (ca.getAttribute('data-sort-value') || '') : '';
        vb = cb ? (cb.getAttribute('data-sort-value') || '') : '';
        return compareSortValues(va, vb, sortState.type, sortState.dir, da, db);
      });

      frag = document.createDocumentFragment();
      for (i = 0; i < arr.length; i++) {
        frag.appendChild(arr[i]);
      }
      tbody.appendChild(frag);
    }

    function render() {
      var active = intervalSec > 0;
      if (select) {
        select.value = String(intervalSec);
      }
      if (badge) {
        badge.classList.toggle('text-bg-success', active);
        badge.classList.toggle('text-bg-secondary', !active);
        dom.setText(badge, active ? 'Ligada (' + intervalSec + ' s)' : 'Desligada');
      }
      if (refreshNow) {
        refreshNow.disabled = loading;
      }
      if (!active) {
        dom.setText(
          status,
          last ? 'Atualização automática desligada. Última às ' + last + '.'
               : 'Atualização automática desligada.'
        );
      } else {
        dom.setText(
          status,
          last ? 'Atualizada às ' + last + ' (a cada ' + intervalSec + ' s).'
               : 'Atualização a cada ' + intervalSec + ' segundos.'
        );
      }
    }

    function scheduleNext() {
      clearTimer();
      if (intervalSec <= 0) {
        return;
      }
      timer = window.setTimeout(function () {
        timer = null;
        if (intervalSec <= 0) {
          return;
        }
        if (document.hidden) {
          skippedWhileHidden = true;
          scheduleNext();
          return;
        }
        reload(true);
      }, intervalSec * 1000);
    }

    function stop() {
      intervalSec = 0;
      skippedWhileHidden = false;
      generation++;
      clearTimer();
      render();
    }

    function applyInterval(sec) {
      var next = parseInterval(sec);
      if (next === 0) {
        stop();
        return;
      }
      intervalSec = next;
      skippedWhileHidden = false;
      generation++;
      clearTimer();
      render();
      reload(true);
    }

    function reload(fromAuto) {
      var current = generation;
      if (loading) {
        return;
      }
      if (fromAuto && intervalSec <= 0) {
        return;
      }
      loading = true;
      skippedWhileHidden = false;
      clearTimer();
      render();
      SSS.fetch(root.getAttribute('data-url')).then(function (response) {
        if (!response.ok) {
          throw new Error('HTTP ' + response.status);
        }
        return response.text();
      }).then(function (html) {
        if (current !== generation) {
          return;
        }
        dom.replaceFragment(root, FRAGMENT_SELECTOR, html, function (fresh) {
          applySort(fresh);
        });
        last = dom.clockTime();
      }).catch(function () {
        if (current !== generation) {
          return;
        }
        if (intervalSec > 0) {
          stop();
          SSS.toast(
            'error',
            'Não foi possível atualizar a lista. A atualização automática foi desligada; recarregue a página.'
          );
        } else {
          SSS.toast('error', 'Não foi possível atualizar a lista. Recarregue a página.');
        }
      }).then(function () {
        loading = false;
        render();
        if (current === generation && intervalSec > 0) {
          scheduleNext();
        }
      });
    }

    dom.on(root, 'change', 'changeInterval', function (_evt, el) {
      applyInterval(el.value);
    });
    dom.on(root, 'click', 'refreshNow', function () {
      reload(false);
    });
    dom.on(root, 'click', 'sortColumn', function (_evt, el) {
      var colIdx = parseInt(el.getAttribute('data-sort-col'), 10);
      var sortType = el.getAttribute('data-sort-type') || 'text';
      var label = el.getAttribute('data-sort-label') || '';
      if (sortState.col === colIdx) {
        sortState.dir = sortState.dir === 'asc' ? 'desc' : 'asc';
      } else {
        sortState.col = colIdx;
        sortState.type = sortType;
        sortState.dir = 'asc';
        sortState.label = label;
      }
      applySort(root.querySelector(FRAGMENT_SELECTOR));
    });
    dom.on(root, 'click', 'resetSort', function () {
      sortState = { col: null, type: null, dir: null, label: '' };
      applySort(root.querySelector(FRAGMENT_SELECTOR));
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && skippedWhileHidden && intervalSec > 0 && !loading) {
        reload(true);
      }
    });
    render();
    applySort(root.querySelector(FRAGMENT_SELECTOR));
  });
}());
