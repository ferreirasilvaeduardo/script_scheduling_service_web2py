/* SSS - Modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES): filtros instantaneos, upload multiplo,
 * visualizacao somente leitura via textContent, backups .bkp/ e exclusao segura.
 * Sem framework JS, sem innerHTML, sem style inline (CSP hermetico, AGENTS §2.3).
 */
(function () {
  'use strict';

  var SSS = window.SSS;
  var dom = SSS.dom;

  SSS.component('scriptFiles', function (root) {
    var subpath = root.getAttribute('data-subpath') || '';
    var urlView = root.getAttribute('data-url-view') || '';
    var urlBackups = root.getAttribute('data-url-backups') || '';
    var urlDownloadBkp = root.getAttribute('data-url-download-bkp') || '';

    var uploadForm = dom.ref(root, 'uploadForm');
    var uploadSubmit = dom.ref(root, 'uploadSubmit');
    var uploadProgress = dom.ref(root, 'uploadProgress');
    var replaceBox = dom.ref(root, 'replaceBox');
    var searchInput = dom.ref(root, 'searchInput');
    var onlyUnregistered = dom.ref(root, 'onlyUnregistered');
    var noMatchRow = dom.ref(root, 'noMatchRow');

    var replaceConfirmed = false;
    var submitting = false;

    function markUploading() {
      submitting = true;
      if (uploadSubmit) {
        uploadSubmit.disabled = true;
        dom.setText(uploadSubmit, 'Enviando…');
      }
      if (uploadProgress) {
        dom.show(uploadProgress, true);
      }
    }

    function applyFilter() {
      var term = String((searchInput && searchInput.value) || '').toLowerCase().trim();
      var onlyUnreg = Boolean(onlyUnregistered && onlyUnregistered.checked);
      var rows = root.querySelectorAll('tr[data-row]');
      var visibleCount = 0;
      var i;
      for (i = 0; i < rows.length; i++) {
        var row = rows[i];
        var name = row.getAttribute('data-name') || '';
        var registered = row.getAttribute('data-registered') === 'Y';
        var show = (term === '' || name.indexOf(term) !== -1) && (!onlyUnreg || !registered);
        row.hidden = !show;
        if (show) {
          visibleCount += 1;
        }
      }
      if (noMatchRow) {
        dom.show(noMatchRow, rows.length > 0 && visibleCount === 0);
      }
    }

    dom.on(root, 'input', 'filter', applyFilter);
    dom.on(root, 'change', 'filter', applyFilter);

    var replaceModal = SSS.modal({
      modal: dom.ref(root, 'replaceModal'),
      backdrop: dom.ref(root, 'replaceBackdrop'),
      initialFocus: dom.ref(root, 'replaceCancel'),
      returnFocus: uploadSubmit
    });

    if (uploadForm) {
      uploadForm.addEventListener('submit', function (evt) {
        if (submitting) {
          evt.preventDefault();
          return;
        }
        if (replaceBox && replaceBox.checked && !replaceConfirmed) {
          evt.preventDefault();
          replaceModal.open();
          return;
        }
        markUploading();
      });
    }
    dom.on(root, 'click', 'confirm-replace', function () {
      replaceConfirmed = true;
      replaceModal.close(false);
      if (uploadForm) {
        markUploading();
        uploadForm.submit();
      }
    });
    dom.on(root, 'click', 'close-replace', function () {
      replaceModal.close();
    });

    var mkdirModal = SSS.modal({
      modal: dom.ref(root, 'mkdirModal'),
      backdrop: dom.ref(root, 'mkdirBackdrop'),
      initialFocus: dom.ref(root, 'mkdirInput'),
      returnFocus: dom.ref(root, 'mkdirTrigger')
    });
    dom.on(root, 'click', 'open-mkdir', function () {
      var input = dom.ref(root, 'mkdirInput');
      if (input) {
        input.value = '';
      }
      mkdirModal.open();
    });
    dom.on(root, 'click', 'close-mkdir', function () {
      mkdirModal.close();
    });

    var viewModal = SSS.modal({
      modal: dom.ref(root, 'viewModal'),
      backdrop: dom.ref(root, 'viewBackdrop'),
      initialFocus: dom.ref(root, 'viewClose'),
      returnFocus: null
    });
    var viewTitle = dom.ref(root, 'viewTitle');
    var viewMeta = dom.ref(root, 'viewMeta');
    var viewCode = dom.ref(root, 'viewCode');
    var viewError = dom.ref(root, 'viewError');

    dom.on(root, 'click', 'open-view', function (evt, target) {
      var name = target.getAttribute('data-name') || '';
      var query = 'subpath=' + encodeURIComponent(subpath) + '&name=' + encodeURIComponent(name);
      dom.setText(viewTitle, name);
      dom.setText(viewMeta, 'Carregando conteúdo…');
      dom.setText(viewCode, '');
      dom.show(viewCode, false);
      dom.show(viewError, false);
      viewModal.open();
      fetch(urlView + '?' + query, { credentials: 'same-origin' })
        .then(function (resp) {
          return resp.json().then(function (data) {
            return { ok: resp.ok, data: data };
          });
        })
        .then(function (res) {
          if (!res.ok || res.data.error) {
            dom.setText(viewMeta, '');
            dom.setText(viewError, res.data.error || 'Não foi possível carregar o arquivo.');
            dom.show(viewError, true);
            return;
          }
          dom.setText(viewMeta, res.data.rel_path + ' (' + res.data.size + ' bytes)');
          dom.setText(viewCode, res.data.content || '');
          dom.show(viewCode, true);
        })
        .catch(function () {
          dom.setText(viewMeta, '');
          dom.setText(viewError, 'Falha de comunicação ao carregar o arquivo.');
          dom.show(viewError, true);
        });
    });
    dom.on(root, 'click', 'close-view', function () {
      viewModal.close();
    });

    var backupsModal = SSS.modal({
      modal: dom.ref(root, 'backupsModal'),
      backdrop: dom.ref(root, 'backupsBackdrop'),
      initialFocus: dom.ref(root, 'backupsClose'),
      returnFocus: null
    });
    var backupsTitle = dom.ref(root, 'backupsTitle');
    var backupsBody = dom.ref(root, 'backupsBody');
    var backupsEmpty = dom.ref(root, 'backupsEmpty');
    var backupsError = dom.ref(root, 'backupsError');
    var backupRowTemplate = dom.ref(root, 'backupRowTemplate');

    function part(row, name) {
      return row.querySelector('[data-part="' + name + '"]');
    }

    dom.on(root, 'click', 'open-backups', function (evt, target) {
      var name = target.getAttribute('data-name') || '';
      var query = 'subpath=' + encodeURIComponent(subpath) + '&name=' + encodeURIComponent(name);
      dom.setText(backupsTitle, 'Versões em .bkp/: ' + name);
      if (backupsBody) {
        backupsBody.replaceChildren();
      }
      dom.show(backupsEmpty, false);
      dom.show(backupsError, false);
      backupsModal.open();
      fetch(urlBackups + '?' + query, { credentials: 'same-origin' })
        .then(function (resp) {
          return resp.json().then(function (data) {
            return { ok: resp.ok, data: data };
          });
        })
        .then(function (res) {
          var items;
          var fragment;
          var i;
          if (!res.ok || res.data.error) {
            dom.setText(backupsError, res.data.error || 'Não foi possível listar as versões.');
            dom.show(backupsError, true);
            return;
          }
          items = res.data.items || [];
          if (!items.length) {
            dom.show(backupsEmpty, true);
            return;
          }
          fragment = document.createDocumentFragment();
          for (i = 0; i < items.length; i++) {
            var item = items[i];
            var row = dom.clone(backupRowTemplate);
            var dl = part(row, 'download');
            var restoreInput = part(row, 'restoreName');
            dom.setText(part(row, 'name'), item.name);
            dom.setText(part(row, 'size'), item.size_label);
            dom.setText(part(row, 'mtime'), item.mtime);
            if (dl) {
              dl.href = urlDownloadBkp + '?subpath=' + encodeURIComponent(subpath) +
                '&backup_name=' + encodeURIComponent(item.name);
            }
            if (restoreInput) {
              restoreInput.value = item.name;
            }
            fragment.appendChild(row);
          }
          if (backupsBody) {
            backupsBody.replaceChildren(fragment);
          }
        })
        .catch(function () {
          dom.setText(backupsError, 'Falha de comunicação ao listar backups.');
          dom.show(backupsError, true);
        });
    });
    dom.on(root, 'click', 'close-backups', function () {
      backupsModal.close();
    });

    var deleteModal = SSS.modal({
      modal: dom.ref(root, 'deleteModal'),
      backdrop: dom.ref(root, 'deleteBackdrop'),
      initialFocus: dom.ref(root, 'deleteCancel'),
      returnFocus: null
    });
    dom.on(root, 'click', 'open-delete', function (evt, target) {
      var name = target.getAttribute('data-name') || '';
      var kind = target.getAttribute('data-kind') || 'item';
      var isLink = target.getAttribute('data-link') === 'Y';
      var inactive = target.getAttribute('data-inactive') || '';
      var nameInput = dom.ref(root, 'deleteName');
      var msg = dom.ref(root, 'deleteMessage');
      var warn = dom.ref(root, 'deleteInactiveWarn');
      if (nameInput) {
        nameInput.value = name;
      }
      if (msg) {
        if (isLink) {
          dom.setText(msg, 'Deseja remover o link simbólico "' + name +
            '"? Apenas o atalho será excluído; o destino real no servidor será preservado.');
        } else {
          dom.setText(msg, 'Deseja excluir permanentemente o(a) ' + kind + ' "' + name +
            '"? Esta ação não pode ser desfeita.');
        }
      }
      if (warn) {
        if (inactive) {
          dom.setText(warn, 'Atenção: há script(s) inativo(s) referenciando este caminho (' +
            inactive + '). Após a exclusão, não será possível reativá-lo(s) sem reenviar o arquivo.');
          dom.show(warn, true);
        } else {
          dom.show(warn, false);
        }
      }
      deleteModal.open();
    });
    dom.on(root, 'click', 'close-delete', function () {
      deleteModal.close();
    });
  });
}());
