#!/usr/bin/env node
// Simulate a Markdown preview that only parses inline $...$ math and render
// KaTeX errors in red. Catches preview-level issues not caught by KaTeX alone.
// Requires: npm install katex markdown-it
const MarkdownIt = require('markdown-it');
const katex = require('katex');
const fs = require('fs');

const path = process.argv[2];
if (!path) {
  console.error('usage: node simulate_markdown.js <file.md>');
  process.exit(2);
}

const md = new MarkdownIt();
md.inline.ruler.after('escape', 'math_inline', (state, silent) => {
  if (state.src[state.pos] !== '$') return false;
  const end = state.src.indexOf('$', state.pos + 1);
  if (end < 0) return false;
  const content = state.src.slice(state.pos + 1, end);
  if (!content.trim()) return false;
  const token = state.push('math_inline', 'math', 0);
  token.content = content;
  state.pos = end + 1;
  return true;
});
md.renderer.rules.math_inline = (tokens, idx) => {
  try {
    return katex.renderToString(tokens[idx].content, { throwOnError: true });
  } catch (e) {
    return '<span class="katex-error" style="color:red">ERR:' +
      e.message.split('\n')[0] + '</span>';
  }
};

const html = md.render(fs.readFileSync(path, 'utf8'));
const errors = [...html.matchAll(/ERR:([^<]*)/g)].map(m => m[1]);
console.log(`${path}: ${errors.length} preview math error(s)`);
errors.forEach((e, i) => console.log(`  ${i + 1}: ${e.slice(0, 180)}`));
process.exit(errors.length ? 1 : 0);
