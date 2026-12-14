# S09.9.3.1 复现
浏览器E2E（需playwright+chromium）:
  NODE_PATH=$HOME/workspace/ui-tools/node_modules node s09-9-3-1/tests/browser_e2e.test.js
Node回归:
  node s09-9-3/tests/formal_page.test.js
  node s09-9-2/tests/retrieval.test.js
iPhone真机: PENDING，步骤见 S09_9_3_1_REPORT.md 第三节；仿真截图在 iphone-materials/（非真机录屏）。
