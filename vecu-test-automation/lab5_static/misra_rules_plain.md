# The MISRA C:2012 rules that fire on virtual-ecu, in plain words

cppcheck prints rule numbers only (the official texts are sold by MISRA).
These one-liners are our own summaries, good enough to know what to look up.

| Rule | Plain meaning | Typical fix |
|---|---|---|
| 10.4 | Both sides of `+`, `<`, `==` should have the same kind of type (no mixing int and double, signed and unsigned) | add a cast or a typed constant (`0.0`, `1U`) |
| 17.7 | Don't silently ignore what a function returns | use the value, or cast the call to `(void)` |
| 12.1 | Make the order of operations obvious with brackets | `(a * b) + c` |
| 15.6 | Every `if`, `else`, `for`, `while` body goes inside `{ }` | add braces even for one line |
| 15.5 | A function should have one exit (`return`) at the end | keep a result variable, return once |
| 18.4 | Avoid `ptr + n` pointer arithmetic | use array indexing `p[n]` |
| 2.2 | No code whose result is never used ("dead code") | delete it |
| 14.4 | An `if` condition must be a real true/false value | `if (count != 0)` instead of `if (count)` |
| 5.9 | Names of `static` functions should be unique across files | rename, e.g. `clamp` -> `pid_clamp` |
| 21.6 | Don't use `<stdio.h>` (printf) in production ECU code | log through a project logging module |

Rules are Mandatory, Required or Advisory. A Required rule may be broken
only with a written, reviewed "deviation" that explains why it is safe.
