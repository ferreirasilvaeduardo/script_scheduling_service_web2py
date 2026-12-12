/* SSS - lista de tickets: atualizacao automatica configuravel (combo) e manual da tabela.
 * O fragmento (tickets/index.load) e renderizado e escapado pelo servidor, que reaplica os mesmos
 * guardas da pagina; aqui so se troca o no (SSS.dom.replaceFragment).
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

  SSS.component('ticketsRefresh', function (root) {
    var select = dom.ref(root, 'interval');
    var badge = dom.ref(root, 'badge');
    var refreshNow = dom.ref(root, 'refreshNow');
    var status = dom.ref(root, 'status');
    var intervalSec = 0;
    var loading = false;
    var skippedWhileHidden = false;
    var last = '';
    var timer = null;
    // Incrementada ao desligar ou trocar o intervalo: respostas antigas sao descartadas.
    var generation = 0;

    function clearTimer() {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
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
        dom.replaceFragment(root, FRAGMENT_SELECTOR, html);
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
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && skippedWhileHidden && intervalSec > 0 && !loading) {
        reload(true);
      }
    });
    render();
  });
}());
