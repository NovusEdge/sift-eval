import { expect, it } from "vitest"

import { diffLines } from "./diffLines"

it("tells file names from changed lines that look like them", () => {
  const diff = `diff --git a/q.sql b/q.sql
--- a/q.sql
+++ b/q.sql
@@ -1,2 +1,2 @@
 select 1
--- old note
+++ counter
diff --git a/b.txt b/b.txt
new file mode 100644
--- /dev/null
+++ b/b.txt
@@ -0,0 +1 @@
+hello
\\ No newline at end of file
`
  expect(diffLines(diff).map((line) => line.kind)).toEqual([
    "file",
    "header",
    "header",
    "hunk",
    "context",
    "removed",
    "added",
    "file",
    "header",
    "header",
    "header",
    "hunk",
    "added",
    "context",
  ])
})
