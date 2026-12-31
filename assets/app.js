/* blog.ainus.dev — 태그 필터 (최소 자바스크립트) */
(function () {
  var filter = document.querySelector("[data-tag-filter]");
  if (!filter) return;
  var buttons = filter.querySelectorAll("button[data-tag]");
  var cards = document.querySelectorAll("[data-post-card]");

  function apply(tag) {
    cards.forEach(function (card) {
      var tags = (card.getAttribute("data-tags") || "").split("|");
      var show = tag === "*" || tags.indexOf(tag) !== -1;
      card.hidden = !show;
    });
    buttons.forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.getAttribute("data-tag") === tag ? "true" : "false");
    });
  }

  filter.addEventListener("click", function (event) {
    var btn = event.target.closest("button[data-tag]");
    if (!btn) return;
    apply(btn.getAttribute("data-tag"));
  });

  apply("*");
})();
