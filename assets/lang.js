/* blog.ainus.dev — 방문자를 자기 언어로 보낸다.
 *
 * 순서: 직접 고른 언어 → 브라우저 언어 → 기기 시간대 → 영어
 * 접속 위치(IP)는 보지 않는다. VPN 으로 바뀌는 값이라 언어 설정보다 덜 맞고,
 * 서버가 없는 사이트라 알 수도 없다. 시간대가 그 자리를 대신한다.
 *
 * 언어가 붙지 않은 주소에서만 옮긴다. /ru/ 처럼 언어를 정해서 온 사람은 그대로 둔다.
 * 고른 언어는 언어 메뉴를 눌렀을 때만 이 브라우저에 저장한다.
 */
(function () {
  "use strict";

  var KEY = "blog-lang";
  var FALLBACK = "en";
  var ZONES = {
    ko: ["Asia/Seoul", "Asia/Pyongyang"],
    zh: ["Asia/Shanghai", "Asia/Urumqi", "Asia/Chongqing", "Asia/Harbin", "Asia/Hong_Kong", "Asia/Macau", "Asia/Taipei"],
    ru: [
      "Europe/Kaliningrad", "Europe/Moscow", "Europe/Simferopol", "Europe/Kirov", "Europe/Volgograd",
      "Europe/Astrakhan", "Europe/Saratov", "Europe/Ulyanovsk", "Europe/Samara", "Asia/Yekaterinburg",
      "Asia/Omsk", "Asia/Novosibirsk", "Asia/Barnaul", "Asia/Tomsk", "Asia/Novokuznetsk", "Asia/Krasnoyarsk",
      "Asia/Irkutsk", "Asia/Chita", "Asia/Yakutsk", "Asia/Khandyga", "Asia/Vladivostok", "Asia/Ust-Nera",
      "Asia/Magadan", "Asia/Sakhalin", "Asia/Srednekolymsk", "Asia/Kamchatka", "Asia/Anadyr",
      "Europe/Minsk", "Asia/Almaty", "Asia/Qyzylorda", "Asia/Qostanay", "Asia/Aqtobe", "Asia/Aqtau",
      "Asia/Atyrau", "Asia/Oral", "Asia/Bishkek"
    ]
  };

  function base(code) {
    return String(code || "").toLowerCase().split("-")[0];
  }

  function readChoice() {
    try { return window.localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function saveChoice(lang) {
    try { window.localStorage.setItem(KEY, lang); } catch (e) { /* 저장이 막힌 브라우저 */ }
  }

  function timeZone() {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { return ""; }
  }

  function isRobot(ua) {
    // CUBOT 은 휴대폰 상표다
    return /bot\b|crawl|spider|slurp|yeti\/|daumoa|mediapartners|facebookexternalhit|lighthouse/i
      .test(String(ua || "").replace(/cubot/gi, ""));
  }

  function fromInside() {
    try { return new URL(document.referrer).origin === location.origin; } catch (e) { return false; }
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[data-lang]");
    if (link) saveChoice(link.getAttribute("data-lang"));
  });

  // 이 글이 있는 언어와 주소. 빌드가 넣은 hreflang 을 그대로 쓴다.
  var paths = {};
  var original = "";
  document.querySelectorAll('link[rel="alternate"][hreflang]').forEach(function (link) {
    var path = new URL(link.href).pathname;
    if (link.hreflang === "x-default") original = path;
    else paths[base(link.hreflang)] = path;
  });

  var here = base(document.documentElement.lang);
  if (!original || paths[here] !== original || isRobot(navigator.userAgent) || fromInside()) return;

  function pick() {
    var wanted = [readChoice()].concat(navigator.languages || [navigator.language]).map(base);
    var zone = timeZone();
    Object.keys(ZONES).forEach(function (lang) {
      if (ZONES[lang].indexOf(zone) !== -1) wanted.push(lang);
    });
    wanted.push(FALLBACK);
    for (var i = 0; i < wanted.length; i++) {
      if (Object.prototype.hasOwnProperty.call(paths, wanted[i])) return wanted[i];
    }
    return here;
  }

  var lang = pick();
  if (lang !== here) location.replace(paths[lang] + location.search + location.hash);
})();
