"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function blocks(name) {
  const doc = fs.readFileSync(path.resolve(__dirname, "..", name), "utf8");
  const scripts = Array.from(doc.matchAll(/<script>([\s\S]*?)<\/script>/g), m => m[1]);
  for (const source of scripts) new vm.Script(source);
  return scripts;
}
const [pricing] = blocks("skills/meituan-local/群友版/麦当劳凑单试算.html");
const quotes = vm.runInNewContext(pricing + "\nquotes", {}, {timeout: 2000});
function product(cents, pack = 0) {
  return {price: cents, start: cents, qual: cents, ship: 0, pack};
}
const coupons = [{min: 3000, off: 1000}, {min: 3800, off: 1800}];
for (const [cost, add, fee, expected, count] of [
  [3500, 300, 0, 2300, 1], [3000, 800, 0, 2300, 0],
  [3500, 300, 600, 2800, 0], [3700, 100, 0, 2300, 1]
]) {
  const base = {...product(cost, 100), ship: 200};
  const chosen = quotes({base, extras: [product(add, fee)], coupons, minOrder: 0}).results[0];
  assert.equal(chosen.total, expected);
  assert.equal(chosen.added.length, count);
}
const [guide] = blocks("web/外卖攻略生成器.html");
const stop = guide.indexOf("let current=null;");
assert.ok(stop > 0);
const {makeGuide, plainText} = vm.runInNewContext(
  guide.slice(0,stop) + "\n;({makeGuide, plainText})", {}, {timeout: 2000}
);
for (const [day, product] of [["29","麦辣鸡腿堡"],["30","板烧鸡腿堡"],["31","不素之霸"]]) {
  assert.ok(plainText(makeGuide("mac", "2026-12-" + day)).includes(product));
}
for (const key of ["mac","kfc","big","mix"]) {
  const g = makeGuide(key, "2027-01-01");
  assert.equal(g.active, false);
  assert.doesNotMatch(plainText(g), /超牛1\+1|8至23点|本期到12月31日/);
}
console.log("Offline price, add-on, tie and date-window checks passed.");
