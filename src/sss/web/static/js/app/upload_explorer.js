/* SSS - Modulo Upload (File Explorer, Fase 2): modais de sobrescrita, nova pasta e exclusao.
 * Sem framework JS, sem innerHTML, sem style inline (CSP hermetico, AGENTS §2.3).
 */
(function () {
  'use strict';

  var SSS = window.SSS;
  var dom = SSS.dom;

  SSS.component('uploadExplorer', function (root) {
    var dirForm = dom.ref(root, 'dirForm');
    var uploadForm = dom.ref(root, 'uploadForm');
    var uploadSubmit = dom.ref(root, 'uploadSubmit');
    var uploadProgress = dom.ref(root, 'uploadProgress');
    var replaceBox = dom.ref(root, 'replace');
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

    dom.on(root, 'change', 'change-dir', function () {
      if (dirForm) {
        dirForm.submit();
      }
    });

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
      var nameInput = dom.ref(root, 'deleteName');
      var msg = dom.ref(root, 'deleteMessage');
      if (nameInput) {
        nameInput.value = name;
      }
      if (msg) {
        if (isLink) {
          msg.textContent = 'Deseja remover o link simbólico "' + name +
            '"? Apenas o atalho será excluído; os dados originais no destino serão preservados.';
        } else {
          msg.textContent = 'Deseja excluir permanentemente o(a) ' + kind + ' "' + name +
            '"? Esta ação não pode ser desfeita.';
        }
      }
      deleteModal.open();
    });
    dom.on(root, 'click', 'close-delete', function () {
      deleteModal.close();
    });
  });
}());
