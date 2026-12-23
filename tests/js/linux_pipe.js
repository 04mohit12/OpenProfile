// Makes standard output behave as a pipe does on Linux, on any computer (tests/test_node_output.py):
// the first 64 KB go out at once, the rest after the call has returned. On Windows the whole text
// goes out at once, so a script that calls process.exit too early is cut off on Linux only.
// Use: NODE_OPTIONS=--require=<this file>
"use strict";
const fs = require("fs");
const PIPE = 65536;

for (const stream of [process.stdout, process.stderr]) {
  stream._writev = null;
  stream._write = (chunk, encoding, done) => {
    const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, encoding);
    let at = 0;
    const next = () => {
      const end = Math.min(at + PIPE, bytes.length);
      while (at < end) at += fs.writeSync(stream.fd, bytes, at, end - at);
      if (at < bytes.length) setTimeout(next, 1); else done();
    };
    next();
  };
}
