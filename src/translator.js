/* AGZH-PATCH: Antigravity 中文界面补丁 —— 运行时翻译器
 * 该文件会被 agzh.py 注入到 app.asar 的 dist/preload.js 末尾。
 * 原理：在渲染进程（隔离世界）里用 MutationObserver 监听 DOM，
 *       对“整段完全匹配”词典的英文文本节点 / 属性做替换，不改动任何业务逻辑。
 * 快捷键：
 *   ⌃⌥⇧L (Ctrl+Alt+Shift+L)  中英文切换（会刷新界面）
 *   ⌃⌥⇧C (Ctrl+Alt+Shift+C)  复制“未翻译文本”清单到剪贴板，便于补充词典
 */
;(function agzh() {
  'use strict';
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  if (window.__agzhLoaded) return;
  window.__agzhLoaded = true;

  var DICT_OBJ = /*__AGZH_DICT__*/ {};
  var PATTERNS_SRC = /*__AGZH_PATTERNS__*/ [];
  var VERSION = '/*__AGZH_VERSION__*/';

  var LS_DISABLED = 'agzh.disabled';
  var disabled = false;
  try { disabled = window.localStorage.getItem(LS_DISABLED) === '1'; } catch (e) { /* ignore */ }

  var DICT = new Map();
  Object.keys(DICT_OBJ).forEach(function (k) { DICT.set(norm(k), DICT_OBJ[k]); });
  var PATTERNS = [];
  PATTERNS_SRC.forEach(function (p) {
    try { PATTERNS.push([new RegExp(p[0]), p[1]]); } catch (e) { /* ignore bad pattern */ }
  });

  // 不翻译这些区域：代码、编辑器、终端、输入框、聊天 Markdown 正文等
  var SKIP = [
    'script', 'style', 'noscript', 'textarea', 'code', 'pre', 'kbd', 'samp', 'svg',
    '[contenteditable=""]', '[contenteditable="true"]', '[contenteditable="plaintext-only"]',
    '.monaco-editor', '.xterm', '.cm-editor', '.markdown-body', '.prose',
    '[data-agzh-skip]', '[translate="no"]'
  ].join(',');
  var ATTRS = ['placeholder', 'title', 'aria-label'];
  var missing = new Set();
  var MAX_MISSING = 5000;

  function norm(s) { return String(s).replace(/\s+/g, ' ').trim(); }
  function looksEnglish(s) { return /[A-Za-z]{2}/.test(s) && !/[\u4e00-\u9fff]/.test(s); }

  function lookup(t) {
    var zh = DICT.get(t);
    if (zh !== undefined) return zh;
    for (var i = 0; i < PATTERNS.length; i++) {
      var m = t.match(PATTERNS[i][0]);
      if (m) {
        return PATTERNS[i][1].replace(/\$(\d)/g, function (_, n) {
          var g = m[+n] || '';
          // 捕获组本身若也在词典中（如 "Thought for 5s" 中的单位），尝试再翻译一次
          return DICT.get(norm(g)) || g;
        });
      }
    }
    return undefined;
  }

  // 纯函数：翻译一段字符串（保留首尾空白）。供测试与 DOM 处理共用。
  function translateString(v) {
    if (!v || v.length > 600) return null;
    var t = norm(v);
    if (!t || !looksEnglish(t)) return null;
    var zh = lookup(t);
    if (zh === undefined) {
      if (missing.size < MAX_MISSING && t.length <= 200) missing.add(t);
      return null;
    }
    var lead = v.match(/^\s*/)[0], trail = v.match(/\s*$/)[0];
    return lead + zh + trail;
  }

  function skipped(el) {
    try { return !!(el && el.closest && el.closest(SKIP)); } catch (e) { return false; }
  }

  function doText(node) {
    var p = node.parentElement;
    if (!p || skipped(p)) return;
    var out = translateString(node.nodeValue);
    if (out !== null && out !== node.nodeValue) node.nodeValue = out;
  }

  function doAttrs(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i];
      if (!el.hasAttribute || !el.hasAttribute(a)) continue;
      var v = el.getAttribute(a);
      var out = translateString(v);
      if (out !== null && out !== v) el.setAttribute(a, out);
    }
    if (el.tagName === 'INPUT' && (el.type === 'button' || el.type === 'submit') && el.value) {
      var o = translateString(el.value);
      if (o !== null && o !== el.value) el.value = o;
    }
  }

  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (skipped(root)) return;
      doAttrs(root);
    }
    var tw = document.createTreeWalker(root, 1 | 4, {
      acceptNode: function (n) {
        if (n.nodeType === 1) {
          var tag = n.tagName;
          if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TEXTAREA' || tag === 'CODE' || tag === 'PRE' ||
              n.isContentEditable || (n.matches && n.matches(SKIP))) return 2; // REJECT 子树
        }
        return 1;
      }
    });
    var n;
    while ((n = tw.nextNode())) {
      if (n.nodeType === 3) {
        var out = translateString(n.nodeValue);
        if (out !== null && out !== n.nodeValue) n.nodeValue = out;
      } else {
        doAttrs(n);
      }
    }
  }

  function onMutations(list) {
    for (var i = 0; i < list.length; i++) {
      var m = list[i];
      if (m.type === 'childList') {
        for (var j = 0; j < m.addedNodes.length; j++) walk(m.addedNodes[j]);
      } else if (m.type === 'characterData') {
        doText(m.target);
      } else if (m.type === 'attributes') {
        if (!skipped(m.target)) doAttrs(m.target);
      }
    }
  }

  function toast(msg) {
    try {
      var d = document.createElement('div');
      d.setAttribute('data-agzh-skip', '');
      d.textContent = msg;
      d.style.cssText = 'position:fixed;z-index:2147483647;left:50%;bottom:32px;transform:translateX(-50%);' +
        'background:rgba(30,30,30,.92);color:#fff;padding:8px 14px;border-radius:8px;font:13px/1.4 system-ui;' +
        'box-shadow:0 4px 16px rgba(0,0,0,.3);pointer-events:none';
      (document.body || document.documentElement).appendChild(d);
      setTimeout(function () { d.remove(); }, 2600);
    } catch (e) { /* ignore */ }
  }

  function onKey(e) {
    if (!(e.ctrlKey && e.altKey && e.shiftKey)) return;
    if (e.code === 'KeyL') {
      e.preventDefault();
      try { window.localStorage.setItem(LS_DISABLED, disabled ? '0' : '1'); } catch (err) { /* ignore */ }
      location.reload();
    } else if (e.code === 'KeyC') {
      e.preventDefault();
      var arr = Array.from(missing).sort();
      var text = JSON.stringify(arr, null, 1);
      var done = function () { toast('已复制 ' + arr.length + ' 条未翻译文本到剪贴板'); };
      try {
        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
      } catch (err) { fallbackCopy(text); done(); }
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.documentElement.appendChild(ta); ta.select();
    try { document.execCommand('copy'); } catch (e) { /* ignore */ }
    ta.remove();
  }

  window.addEventListener('keydown', onKey, true);

  // 暴露给 Node 测试用（浏览器里无副作用）
  if (typeof module !== 'undefined' && module && module.exports && window.__agzhTest) {
    module.exports = { translateString: translateString, lookup: lookup, missing: missing };
  }

  if (disabled) return;

  function start() {
    try { document.documentElement && document.documentElement.setAttribute('lang', 'zh-CN'); } catch (e) { /* ignore */ }
    walk(document.documentElement || document);
    new MutationObserver(onMutations).observe(document, {
      subtree: true, childList: true, characterData: true,
      attributes: true, attributeFilter: ATTRS
    });
  }

  if (document.documentElement) start();
  else document.addEventListener('readystatechange', function once() {
    document.removeEventListener('readystatechange', once); start();
  });
})();
