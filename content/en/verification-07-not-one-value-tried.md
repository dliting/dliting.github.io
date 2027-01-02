---
slug: verification-07-not-one-value-tried
title: "Foundations of Program Verification (Part 7): Eliminating Inequalities and Proving Unsatisfiability"
date: 2027-01-02
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173391997
  date: 2027-01-02
translated: 2027-01-02
---
Tests never enter a certain branch. How can you tell whether the test cases were chosen badly, or whether no input could ever satisfy the conditions along the path?

This part uses one unreachable branch to introduce the **Fourier–Motzkin elimination** method. It turns a set of inequalities over several variables, step by step, into inequalities containing only constants. We will work one example out by hand, implement the process in Python, and finally see how four numbers are enough to double-check a proof of unsatisfiability.

## 1. Proving a branch is unreachable

Suppose a program first checks a relation between two inputs, and then decides whether to run `work()` based on the size of `x`. To see the inequalities clearly on their own, `x` and `y` in this part's pseudocode are read as real numbers: arithmetic is exact, with no integer wraparound and no floating-point rounding.

```text
if x >= 0 and y >= 2*x + 1 and x + y <= 7:
    if 2*x >= 5:
        work()
```

Look at the outer condition alone. Since `y` is at least `2x + 1`, `x + y` is at least `3x + 1`. The outer condition also requires `x + y ≤ 7`, so `3x + 1 ≤ 7`, that is, `x ≤ 2`.

The inner condition, however, demands `x ≥ 2.5`. So no matter what values come in, the program never calls `work()`.

There is a detail worth noticing in that argument. The program checks two variables, yet we never picked a concrete value for either one. After deriving `x ≤ 2`, we no longer even need to mention `y`. This process of removing a variable from a set of constraints is called **elimination**.

## 2. What survives after a variable is eliminated

If all you want is to decide whether this branch can run, the contradiction above is enough. To turn elimination into a general algorithm, one more question has to be answered. Does the range `0 ≤ x ≤ 2` obtained after eliminating `y` contain a value for which no suitable `y` exists at all?

Writing the two inequalities about `y` from the outer condition side by side makes the question visible.

```text
2x + 1 ≤ y ≤ 7 − x
```

For a given `x`, any `y` can be picked as long as the left end does not exceed the right end. With `x = 1`, `y` may be any real number between 3 and 6. At `x = 2` both bounds equal 5, and one value is still left. Move further right and the lower bound passes the upper bound: no such `y` exists any more.

![The outer conditions form a triangle with vertices (0, 1), (0, 7) and (2, 5). At x = 1, y can range from 3 to 6, and the whole triangle projects onto the closed interval from 0 to 2 on the x-axis.](/assets/img/verification-07-not-one-value-tried/fig-07-projection-en.png)

*Figure 1. After eliminating y, exactly the x values that pass the outer checks remain*

In the figure, the points satisfying all outer conditions form the **feasible region**. Dropping each point vertically onto the `x`-axis yields an interval: the **projection** of the feasible region onto that axis.

From a programmer's point of view, if you only know `x`, the eliminated constraint answers the question "does some `y` exist that makes the outer condition true". The word "exists" cannot be dropped. `x = 1` lies inside the projection: pairing it with `y = 4` passes the checks, while pairing it with `y = 7` does not.

## 3. Why every lower bound must meet every upper bound

With a single upper bound and a single lower bound, one comparison suffices. What if there are two lower bounds and two upper bounds?

```text
x ≥ 1       x ≤ 3
x ≥ 5       x ≤ 8
```

Checking row by row, both `1 ≤ 3` and `5 ≤ 8` hold. Taken together, the two rows demand that `x` be at least 5 and at most 3. Comparing only within each row misses this contradiction.

Here the bounds are constants, so comparing the largest lower bound with the smallest upper bound is enough. When eliminating one of several variables, the bounds usually still contain other variables. Given `y ≥ x` and `y ≥ 2 − x`, which lower bound is larger depends on which side of 1 `x` lies on.

Fourier–Motzkin elimination pairs every lower bound with every upper bound and requires each lower bound not to exceed its paired upper bound. Two directions of reasoning make this sound.

- If the original constraints have a solution, then in that solution every lower bound is at most the variable's actual value and every upper bound is at least it. So every paired condition must hold.
- Conversely, if values for the remaining variables satisfy the kept constraints and all paired conditions, the largest lower bound never exceeds the smallest upper bound. Taking the largest lower bound as the eliminated variable's value satisfies both sides at once.

With only lower bounds, take the largest; with only upper bounds, take the smallest. Constraints that do not mention the variable are always kept, such as `x ≥ 0` from Section 1.

This reasoning covers finite sets of linear inequalities written with `≤` and `≥`, over the reals and also when coefficients and variables are rational. If the variable must be an integer, a nonempty interval may still contain no integer. Two conditions show the gap:

```text
2x ≥ 1
2x ≤ 1
```

Both bounds equal 0.5, and pairing gives `0 ≤ 0`. A real solution exists, but no integer solution does. So on integer constraints this method can still prove unsatisfiability when it derives a contradiction, yet failing to derive one does not guarantee an integer solution.

## 4. Implementing elimination in Python

By hand we first move `y` alone to one side of the inequality. A program can skip division and instead cancel the `y` coefficients in two inequalities directly.

Rewrite all four conditions as `ax + by + c ≤ 0`. With the variable order fixed, one tuple `(a, b, c)` stores one constraint.

| No. | Condition in the program | Inequality, normalized | Coefficients |
|---|---|---|---|
| A | `x ≥ 0` | `−x ≤ 0` | `(-1, 0, 0)` |
| B | `y ≥ 2x + 1` | `2x − y + 1 ≤ 0` | `(2, -1, 1)` |
| C | `x + y ≤ 7` | `x + y − 7 ≤ 0` | `(1, 1, -7)` |
| D | `2x ≥ 5` | `−2x + 5 ≤ 0` | `(-2, 0, 5)` |

To eliminate `y`, note its coefficient is −1 in B and 1 in C, so adding the two rows gives `3x − 6 ≤ 0`. Place this new constraint next to the inner condition D: the `x` coefficients are 3 and −2, and plain addition no longer cancels them.

The trick is to multiply the first row by 2 and the second by 3. Both multipliers are positive, so the inequality direction is unchanged. When adding, `6x` and `−6x` cancel, and the constants leave `−12 + 15 = 3`. The result is the impossible inequality `3 ≤ 0`.

Below is the core routine for eliminating one column. `col` names the column to eliminate: 0 for `x`, 1 for `y`. A positive coefficient marks an upper bound, a negative one a lower bound, and rows with a zero coefficient pass straight through. The eliminated column is kept (as zeros) so later rounds can reuse the same column numbers.

```python
def eliminate(rows, col):
    # Each row ends with the constant term; col selects a variable.
    upper = [r for r in rows if r[col] > 0]
    lower = [r for r in rows if r[col] < 0]
    out = [r for r in rows if r[col] == 0]

    # Positive multipliers cancel the selected coefficient.
    for hi in upper:
        for lo in lower:
            a, b = -lo[col], hi[col]
            out.append(tuple(a * p + b * q for p, q in zip(hi, lo, strict=True)))
    return out
```

In the inner loop, `hi` supplies an upper bound and `lo` a lower bound. Taking the other row's coefficient in this column as the multiplier yields exactly the `a = 2` and `b = 3` from before. `zip` pairs up numbers at the same positions, so the final column, the constant, participates too. When upper or lower bounds are missing, the loop creates no rows, which matches the one-sided constraints of the previous section.

Next, eliminate `y` from the outer conditions, then add the inner condition D and eliminate `x`.

```python
projected = eliminate(bounds, 1)
print("After y:", projected)
final = eliminate(projected + [guard], 0)
print("After x:", final)
```

Running this with Python 3.13 prints:

```text
After y: [(-1, 0, 0), (3, 0, -6)]
After x: [(0, 0, -6), (0, 0, 3)]
```

The first line of the output above is the result of eliminating `y`, the second the result of eliminating `x`. Why does the second round produce two results? Eliminating `x`, the upper bound comes from `3x − 6 ≤ 0`, itself obtained by eliminating `y` from B and C in the previous step; A and D each give a lower bound. Pairing this upper bound with A yields `−6 ≤ 0`, always true; pairing it with D yields `3 ≤ 0`, always false. All constraints must hold at once, so a single contradiction is enough to declare the branch unreachable.

The full program also contains a function that checks whether a result after elimination holds identically. If every variable coefficient is zero and the constant is positive, it can never hold. Otherwise, if every variable coefficient is zero and the constant is negative, it holds identically. The full program is listed at the end.

## 5. The infeasibility certificate

Suppose the program that checks the proof was handed only the original four constraints. Does it have to run the elimination algorithm again?

Read backwards from `3 ≤ 0`: the first step used B and C, the second multiplied their sum by 2 and added 3 times D. In total that is `2B + 2C + 3D`. Writing the multiplier for each constraint in the order A, B, C, D gives `(0, 2, 2, 3)`.

![The outer constraints imply x is at most 2, while the inner one requires x to be at least 2.5. Multiplying the four constraints by 0, 2, 2 and 3 cancels both variable columns and leaves the constant 3.](/assets/img/verification-07-not-one-value-tried/fig-07-certificate-en.png)

*Figure 2. Intervals with no overlap on the number line mirror the algebraic contradiction 3 ≤ 0*

The checker only has to confirm that the multipliers are all nonnegative, form the weighted sum of the original inequalities with them, and confirm that every variable coefficient became zero while the constant is positive. If the original constraints had a solution, plugging it in would make every left-hand side at most zero. A weighted sum with nonnegative multipliers could then only be less than or equal to zero—never 3.

Those four numbers form an **infeasibility certificate**. The final `True` printed by the program comes from the certificate checker, which reads only the original constraints and the multipliers; it never needs to know the elimination order.

This certificate is not luck specific to the example. One equivalent form of Farkas' lemma says a finite system of real linear inequalities `Ax ≤ b` is infeasible exactly when a contradiction in the constants can be derived by a nonnegative linear combination. The integer example `2x = 1` from Section 3 has a real solution, so of course no such certificate exists for it.

## 6. Fourier's other line of work

The Fourier here is the same mathematician who studied heat conduction and introduced Fourier series. As early as the 1820s he described systems of linear inequalities in three variables with polyhedra in three-dimensional space. Replace the triangle in Figure 1 with a 3-D polyhedron: eliminating one variable leaves its projection onto a coordinate plane.

In 1826 Fourier published a short paper on inequalities. He had also planned a chapter on the theory of inequalities in a book on equations, but did not finish it before his death.

Nearly a century later, a second line of descent came from ballot counting. In 1917 Lloyd L. Dines studied this question: with the ballots already cast and different weights assigned to first, second and third choices, which scoring schemes make a given candidate win? With the ballots known, a candidate's total is a linear function of the weights, and comparing two candidates produces an inequality over the weights. Dines used elimination to study whether such inequalities could hold simultaneously.

Theodore Motzkin's doctoral dissertation, completed in 1934 and published in 1936, studied linear inequalities systematically. Today the variable-by-variable method carries both names.

## 7. The cost of elimination

If one variable has 10 lower bounds and 10 upper bounds, eliminating it produces 100 constraints. If those 100 constraints happen to give the next variable 50 upper and 50 lower bounds, the next round makes 2500 pairings. This says nothing yet about the cost of multiplication inflating the coefficients.

If some column has `p` positive coefficients and `q` negative ones, with `r` rows whose coefficient is zero, the code creates `p × q` rows and keeps `r` rows unchanged. The next round then handles `p × q + r` rows.

Take constraints A, B, C, D. Eliminating `x` first pairs two upper bounds with two lower bounds, creating 4 rows. Eliminating `y` first: one upper-lower pair creates 1 row, 2 rows are kept as-is, 3 rows in total. Counting the positive, negative and zero coefficients of each column before elimination tells you which order is cheaper for the next step.

If you only care whether the constraints are satisfiable, materializing the whole projection round after round may do a lot of extra work. For linear real arithmetic, Z3 mainly uses the dual simplex method: it maintains a candidate assignment, repairs violated constraints one at a time, and avoids generating all pairings explicitly. Z3 also ships the `fm` tactic, ready to use when elimination is what you need.

The programs in this part use only integer coefficients. Although the variables range over the reals, elimination performs only integer multiplications and additions, so Python computes the final constant 3 exactly. But what if coefficients were floating-point—could an inequality that should collapse to `0 ≤ 0` be misjudged as a contradiction? The next part looks at exactly such an example.

## Further reading

- [Linear inequalities and Farkas' lemma](https://www.cse.iitb.ac.in/~rgurjar/CS602_2020/LectureNotes/lec6.pdf), deriving infeasibility certificates through elimination.
- Tinne Hoff Kjeldsen, [Different motivations and goals in the development of the theory of linear inequalities](https://old.math.nsc.ru/LBRT/g2/english/ssk/kjeldsen_farkas.pdf), on the work of Fourier, Farkas, Motzkin and others.
- The Z3 Guide, [Algorithms for theories of arithmetic](https://microsoft.github.io/z3guide/docs/theories/Arithmetic/) and the [fm elimination tactic](https://microsoft.github.io/z3guide/docs/strategies/summary/#tactic-fm).

## Full program listing

```python
def eliminate(rows, col):
    # Each row ends with the constant term; col selects a variable.
    upper = [r for r in rows if r[col] > 0]
    lower = [r for r in rows if r[col] < 0]
    out = [r for r in rows if r[col] == 0]

    # Positive multipliers cancel the selected coefficient.
    for hi in upper:
        for lo in lower:
            a, b = -lo[col], hi[col]
            out.append(tuple(a * p + b * q for p, q in zip(hi, lo, strict=True)))
    return out


def is_contradiction(row):
    # A positive constant with no variables means c <= 0 is false.
    return all(a == 0 for a in row[:-1]) and row[-1] > 0


def verify_certificate(rows, weights):
    # Check the proposed proof using only the original inequalities.
    if len(weights) != len(rows) or any(w < 0 for w in weights):
        return False
    total = tuple(sum(w * v for w, v in zip(weights, column, strict=True))
                  for column in zip(*rows, strict=True))
    return is_contradiction(total)


# Columns are x, y, and the constant, in that order.
bounds = [
    (-1,  0,  0),  # x >= 0
    ( 2, -1,  1),  # y >= 2x + 1
    ( 1,  1, -7),  # y <= 7 - x
]
guard = (-2, 0, 5)  # x >= 5/2

# Eliminate y first to get the range of x, then add the inner condition and eliminate x.
projected = eliminate(bounds, 1)
print("After y:", projected)
final = eliminate(projected + [guard], 0)
print("After x:", final)
print("Unreachable:", any(is_contradiction(r) for r in final))

# The checker does not need to know the elimination order.
print("Certificate:", verify_certificate(bounds + [guard], (0, 2, 2, 3)))
```

Running the program prints:

```text
After y: [(-1, 0, 0), (3, 0, -6)]
After x: [(0, 0, -6), (0, 0, 3)]
Unreachable: True
Certificate: True
```
