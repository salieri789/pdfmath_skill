#!/usr/bin/env node
// Strict KaTeX validation of every display and inline formula in a markdown file.
// Requires: npm install katex
const katex = require('katex');
const fs = require('fs');

const path = process.argv[2];
if (!path) {
  console.error('usage: node validate_formulas.js <file.md>');
  process.exit(2);
}

let md = fs.readFileSync(path, 'utf8');
const blocks = [];
md = md.replace(/\$\$([\s\S]*?)\$\$/g, (m, f) => {
  blocks.push(f);
  return 'BLOCKPLACEHOLDER';
});
const inline = [...md.matchAll(/\$([^$\n]+?)\$/g)].map(m => m[1]);

let fail = 0;
blocks.forEach((f, i) => {
  try {
    katex.renderToString(f, { displayMode: true, throwOnError: true, strict: 'ignore' });
  } catch (e) {
    fail++;
    console.log(`BLOCK ${i + 1} FAIL: ${e.message.split('\n')[0]} | ${f.slice(0, 100)}`);
  }
});
inline.forEach((f, i) => {
  try {
    katex.renderToString(f, { throwOnError: true, strict: 'ignore' });
  } catch (e) {
    fail++;
    console.log(`INLINE ${i + 1} FAIL: ${e.message.split('\n')[0]} | ${f.slice(0, 100)}`);
  }
});

console.log(`${path}: ${blocks.length} display + ${inline.length} inline = ` +
  `${blocks.length + inline.length} formulas; ${fail} failure(s)`);
process.exit(fail ? 1 : 0);
