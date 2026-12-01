'use strict';
// Exact origin comparison (scheme + host + port). Never use string prefixes: 'http://127.0.0.1:8899'
// is a prefix of 'http://127.0.0.1:88990' and of 'http://127.0.0.1:8899.attacker.example'.
function originOf(u) { try { return new URL(u).origin; } catch { return null; } }
function sameOrigin(u, origin) { const o = originOf(u); return o !== null && o !== 'null' && o === originOf(origin); }
module.exports = { originOf, sameOrigin };
