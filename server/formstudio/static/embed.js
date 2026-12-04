/* FormStudio embed: put this script tag where the form should appear.

     <script src="https://forms.example.com/embed/contact.js" async></script>

   It adds the form in a frame that always fits it (no inner scrollbar), see-through so
   your page's background shows. The page's own address can fill in fields:
   ?source=newsletter fills a field whose key is "source". */
(function () {
  var script = document.currentScript;
  if (!script) return;
  var base = '__BASE__', slug = '__SLUG__', title = '__TITLE__';
  var origin = new URL(base).origin;
  var params = new URLSearchParams(location.search);
  var query = new URLSearchParams({ embed: '1' });
  params.forEach(function (value, key) { if (key !== 'embed') query.append(key, value); });
  Object.keys(script.dataset).forEach(function (key) { query.set(key, script.dataset[key]); });

  var frame = document.createElement('iframe');
  frame.src = base + '/f/' + slug + '?' + query.toString();
  frame.title = title;
  frame.setAttribute('scrolling', 'no');
  frame.style.cssText = 'display:block;width:100%;height:520px;border:0;overflow:hidden;background:transparent;color-scheme:normal';
  script.parentNode.insertBefore(frame, script.nextSibling);

  var loads = 0;
  window.addEventListener('message', function (event) {
    if (event.source !== frame.contentWindow || event.origin !== origin) return;
    var data = event.data || {};
    if (typeof data.height === 'number' && data.height > 0) frame.style.height = data.height + 'px';
    // After sending (problems or thank-you), bring the top of the form back into view.
    if (data.formstudio === 'loaded' && loads++ > 0 && frame.getBoundingClientRect().top < 0) {
      frame.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  });
})();
