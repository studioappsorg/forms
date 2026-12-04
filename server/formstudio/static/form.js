/* FormStudio: steps and conditional questions. Without JavaScript every step and question
   shows and the server applies the same rules, so nothing here is needed to send a form. */
(function () {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();

  function start() {
    Array.prototype.forEach.call(document.querySelectorAll('form.fs-form'), function (form) {
      conditions(form);
      steps(form);
    });
  }

  function each(list, fn) { Array.prototype.forEach.call(list, fn); }

  // ---- Questions that depend on an earlier answer ------------------------------------

  function conditions(form) {
    var dependents = form.querySelectorAll('[data-if]');
    if (!dependents.length) return;

    function answers(key) {
      var out = [];
      each(form.elements, function (el) {
        if (el.name !== key || el.disabled) return;
        if (el.type === 'radio' || el.type === 'checkbox') { if (el.checked) out.push(el.value); }
        else if (el.value) out.push(el.value);
      });
      return out;
    }

    function update() {
      // In order, so a question hidden earlier also hides what depends on it.
      each(dependents, function (el) {
        var key = el.getAttribute('data-if');
        var want = el.getAttribute('data-if-value') || '';
        var source = form.querySelector('[data-key="' + key + '"]');
        var shown = !(source && source.hidden) && answers(key).some(function (v) {
          return v === want || (v.toLowerCase() === 'yes' && want.toLowerCase() === 'yes');
        });
        el.hidden = !shown;
        each(el.querySelectorAll('input, select, textarea'), function (input) { input.disabled = !shown; });
      });
    }
    form.addEventListener('change', update);
    form.addEventListener('input', update);
    update();
  }

  // ---- Steps ---------------------------------------------------------------------------

  function steps(form) {
    var sections = form.querySelectorAll('.fs-step');
    if (sections.length < 2) return;
    var back = form.querySelector('.fs-back');
    var next = form.querySelector('.fs-next');
    var submit = form.querySelector('.fs-submit');
    var progress = form.querySelector('.fs-progress');
    var bar = progress.querySelector('span');
    var text = progress.querySelector('.fs-progress__text');
    var last = sections.length - 1;
    var current = 0;
    form.classList.add('fs-stepped');
    progress.hidden = false;

    function show(index, focus) {
      current = index;
      each(sections, function (section, i) { section.hidden = i !== index; });
      back.hidden = index === 0;
      next.hidden = index === last;
      submit.hidden = index !== last;
      var title = sections[index].getAttribute('data-title');
      text.textContent = 'Step ' + (index + 1) + ' of ' + sections.length + (title ? ': ' + title : '');
      bar.style.width = ((index + 1) / sections.length) * 100 + '%';
      if (focus) {
        var top = form.getBoundingClientRect().top;
        if (top < 0) form.scrollIntoView({ behavior: 'smooth', block: 'start' });
        var first = sections[index].querySelector('input:not([type=hidden]):not(:disabled), select, textarea');
        if (first) first.focus({ preventScroll: true });
      }
    }

    function stepIsValid() {
      var fields = sections[current].querySelectorAll('input, select, textarea');
      for (var i = 0; i < fields.length; i++) {
        var field = fields[i];
        if (!field.disabled && !field.checkValidity()) { field.reportValidity(); return false; }
      }
      return true;
    }

    function forward() { if (stepIsValid()) show(Math.min(current + 1, last), true); }

    next.addEventListener('click', forward);
    back.addEventListener('click', function () { show(Math.max(current - 1, 0), true); });
    // Enter (or a send attempt) before the last step goes to the next step instead.
    form.addEventListener('submit', function (event) {
      if (current === last) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      forward();
    }, true);

    // Coming back with problems: start at the first step that has one.
    var start = 0;
    var problem = form.querySelector('.has-error');
    each(sections, function (section, i) { if (problem && !start && section.contains(problem)) start = i; });
    show(start, false);
  }
})();
