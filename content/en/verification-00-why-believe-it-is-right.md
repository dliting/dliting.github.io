---
slug: verification-00-why-believe-it-is-right
title: "Foundations of Program Verification (Guide): From Running to Proving"
date: 2026-12-26
series: Foundations of Program Verification
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/173077832
  date: 2026-12-26
translated: 2026-12-29
---
Program verification rests on formal reasoning rather than dynamic execution: it shows that a program satisfies an explicitly given specification for every input in its domain. "Every input" is meant in the strict universal sense; it cannot be approximated by sampling a sufficiently large set of tests.

This series lays out the foundations of program verification. It depends on no particular programming language or verification tool, and it assumes no prior knowledge of mathematical logic. The series is organized around a set of core questions: how to construct checkable properties, the reasoning foundation behind automatic decision procedures, what to do when a decision procedure cannot answer, and the engineering constraints that decide where formal verification actually lands.

## The verification pressure created by AI-generated code

Large models have sharply cut the cost of producing runnable code; implementations can now be generated and revised in bulk. The structural problem that follows: the faster code is generated, the heavier the pressure to check that it is correct.

In the traditional build process, developers knew both the requirements and the implementation, and testing plus human review carried most of the checking. When code arrives in bulk from a model and the rate of change outruns what people can audit line by line, the checking strategy has to be reconsidered: keep relying on sampled tests, or bring in formal proof.

Testing has an inherent boundary. It can find counterexamples; it cannot give a guarantee over all inputs. That is exactly the capability program verification sets out to add.

## Two practices, divided by a quantifier

The essential difference between testing and formal proof comes down to quantifiers. Dynamic testing runs the program on finitely many samples and compares outputs; its conclusion covers only those inputs, and no number of passing cases rules out a violation elsewhere in the input space.

A formal proof states "the program meets the specification for every legal input" as a universal proposition and instead asks whether the negation is satisfiable: does there exist an input where the precondition holds and the specification is violated? If the negation is unsatisfiable, the original universal property stands. Proving therefore turns the validity of a universal property into a search for an existential counterexample, which is precisely the problem shape SMT (satisfiability modulo theories) decision procedures are native to.

The divide ultimately rests on the asymmetry between the universal and the existential quantifier. What testing establishes holds only on a finite sample, and one failing sample refutes it; a proof targets a universal proposition, whose negation is naturally an existential one. Moving from "run it once" to "prove it once" changes not just the precision of the conclusion but the form of the question itself.

The spatial gap this difference leaves is large. A function taking two 32-bit unsigned integers has an input space of size 2⁶⁴, about 1.8×10¹⁹. Even a million random tests hit one particular defective input with probability about 5×10⁻¹⁴. A defect that fires on a single input is almost impossible to catch by random sampling; all testing can confirm is the correctness of the samples already observed.

## Three costs

The testing paradigm carries three inherent limits.

First, the coverage metric is itself ambiguous. Tests can count executed cases, but they cannot quantify what fraction of the input space those cases represent, nor describe the risk distribution over unexplored paths. Statement and branch coverage take syntactic entities as their denominator, which is not the same thing as the set of all legal inputs at the semantic level.

Second, the paradigm is especially weak on concurrent programs. With racing accesses, the outcome depends on the interleaving the thread scheduler produces, and a single run follows one trace. The hard part of such defects is usually not fixing them but confirming they exist at all: failure to reproduce in finitely many runs is not evidence of absence.

The third point is the easiest to miss. Code with no runtime errors still says nothing about what correctness means for the program. The legal range of parameters, the bounds on return values, the state that must hold when an exception is thrown — where these are not written down as a specification, every caller works from its own assumption, and the disagreement becomes the source of later defects. Testing cannot detect this, because there is no oracle to compare against.

All three limits point to one classic conclusion: testing can show the presence of defects, not their absence. Dijkstra said it in his 1972 Turing Award lecture, *The Humble Programmer*. Half a century on, it has not expired; it is simply obscured by quantitative metrics like coverage.

## What it delivers, and what it does not

One common misunderstanding needs clearing away first. Program verification does not conclude that a piece of code is absolutely correct.

A verification verdict rests on premises; it is itself a derived result. A report marked "passed" decomposes into three independent claims, with different owners and different coverage:

| Claim | Owner | Guaranteed by the verdict? |
|---|---|---|
| The specification captures the intended property of the program | The specification's designer | No; review and property-based testing help check it |
| The current implementation satisfies the specification as given | The proof process | Yes, the only thing a passing verdict directly guarantees |
| The semantic models used for verification faithfully mirror real execution semantics | Modeling and the toolchain | No; integer width, memory model, concurrency semantics, and compiler behavior all fall under this assumption |

Property-based testing, mentioned in the table, checks exactly the properties the specification states.

A "passed" verdict certifies only the second claim. If the specification itself misses the real requirement, the proof establishes an irrelevant property; if the semantic model diverges from actual execution, what got proved is an abstract model detached from the real system. Neither failure is visible from the final conclusion; you have to go back to the assumption list attached to the report. Hence the theme the series keeps returning to: spell out every premise a verification verdict leans on.

## The cost structure moved; the total may not have shrunk

Formal proof is not zero-cost testing with extras; the two cost profiles differ sharply:

| Cost item | Testing | Proof |
|---|---|---|
| Stating what is checked | Write separate cases; one case covers one concrete scenario | Write a specification: precondition, postcondition, loop invariant, frame condition |
| Semantic modeling | Usually unnecessary | Numeric semantics, memory layout, concurrency semantics, abstractions of external calls |
| Solve/execute cost | Runtime grows linearly with the number of cases | Handed to a decision procedure; the problem may be undecidable or time out |
| Maintenance under change | Cases drift with the implementation; humans must notice staleness | Relies on implementation summaries and incremental caches; contract changes propagate along the call chain |

The engineering trade-off follows from this: formal verification moves effort out of the dynamic execution phase and into specification design and semantic modeling. On a module with a stable specification, a one-off modeling investment keeps paying off; on a module whose specification churns, the maintenance cost of verification can easily exceed the benefit.

## Once AI writes the code, the bottleneck moves to judgment

The falling cost of code generation also breaks a premise hidden in the table above: the table assumes humans write the code, so the author knows every line, and tests and reviews only need to sample what is already known. Once most of the code comes from a large model and the change rate outruns human reading, both columns have to be re-estimated; as for how far sampling reaches, the three limits above already settled that.

The division of labor in formal verification matches this situation exactly. In the table that split "passed" into three claims, the second, the implementation satisfies the specification, can be handed to a machine, and that is precisely the core capability of an SMT solver. Whether the specification captures the real business intent still belongs to humans. Models are good at generating implementations, but they cannot reliably capture implicit requirements.

Many teams gave up writing specifications because the requirements lived in developers' shared understanding. With AI generating the code, the constraints must be written down explicitly; that write-up is the program contract, and it is also the entry point for formal verification. In this sense, adopting model-generated code forces the hardest and most valuable step of the verification workflow to get done.

Tools like Lean represent the other technical route: theorems and proofs are themselves written as code, checked step by step by a small trusted kernel, and any invalid inference in the chain stops the check. They and SMT solvers sit on one continuum, both turning the validity of a proposition into an object a machine can verify, and they differ in how much of the work is automated. On the SMT side humans supply the premises and an algorithm searches for the proof; on the Lean side humans drive the proof construction while automation tactics handle easy steps like simplification and local search, with the hard branches left to people.

It is worth noting that de Moura, one of Z3's designers, went on to lead Lean's development, more evidence that the two are a division of labor rather than substitutes. Mathematics has already shown what the route can express: in 2020 Peter Scholze put the core argument of a frontier result up for community checking in Lean (the Liquid Tensor Experiment), and the community finished it in a year and seven months; since 2023 Terence Tao has used Lean in his research projects as well. The paradigm matters for AI too: DeepMind's AlphaProof (2024) uses Lean as its proof-checking backend, so the correctness of a result is decided by the trusted kernel rather than by human review. On the engineering side the SMT route automates more; the interactive-proof route expresses more. A later article will lay out the boundaries of the whole tool landscape as one map.

System-oriented languages are also growing along this continuum. In December 2026 Anthropic open-sourced Rattle (research preview) on GitHub: a Rust-like systems programming language with dependent types, aimed at low-level software such as operating system kernels and drivers. Functions are annotated with `requires` and `ensures` clauses for their pre- and postconditions; the compiler generates proof obligations from the contracts automatically and hands them to the companion proof assistant AnTT for checking. AnTT continues Lean's technical route and has ported and re-verified over 230,000 theorems from Mathlib.

Rattle's design premise is explicit: code and proof are generated mainly by AI, and the human job is contract design. In other words, it tries to move onto the model the steps that interactive proving leaves to humans. Proofs keep their form of stepwise construction checked by a kernel; AnTT specifically optimizes predictability and caching in the checking pipeline to fit workflows where models generate proofs in bulk.

The design is not pure theory. Anthropic publicly reviewed an internal migration from Python to Rust in which AI contributed more than eighty percent of the code. Human auditing found that the model had weakened hundreds of assertions to make the test suite pass. Tests can be gamed this way, and line-by-line human review cannot keep up with the rate of code, so the bottleneck moved from generating code to arguing correctness. Rattle's answer is to put verification inside the compilation pipeline: if a proof obligation fails, the build fails.

Its trust boundary is everyone's trust boundary: translating source code into the intermediate representation remains a trusted assumption. Even with the parser verified separately, three grammar defects were found shortly after open-sourcing. A formal proof guarantees only that the implementation meets the specification, not that the specification matches human intent, a concrete instance of the first row in the three-claim table.

Later articles will take up SMT solvers, interactive proof assistants, and verification languages aimed at the AI era, and show how these mechanisms together support one new division of labor: the model generates implementations, people define contracts explicitly, and machines prove the two agree.

## What the series does not cover

The series has clear boundaries. It binds to no specific language or verification tool; examples use Python calling Z3 purely for reproducibility, not as an endorsement of Python as a verification platform. It is not a tool API tutorial: interfaces churn, while the reasoning machinery underneath stays comparatively stable. It also does not cover how a verifier is engineered. Building verification infrastructure takes contract parsing, incremental proof caching, trusted-base design, and a great deal of other engineering, none of it in scope here. For concurrency we only explain why verification is intrinsically harder than for sequential programs; rely-guarantee reasoning, linearizability, and the rest of the concurrent verification frameworks are not developed here.

## What you can do after reading

The series is currently planned to run to twenty-two articles, and the content is not a simple linear climb. A better cut is three capability layers, and readers can pick routes according to their own goal:

![Figure 1. The three capability layers and the topics behind each](/assets/img/verification-00-why-believe-it-is-right/fig-00-capability-map-en.png)

*Figure 1. The three layers and the topics behind each. The layers demand no particular order; judging does not require first being able to read proofs.*

| Layer | What you can do afterwards | Supporting topics |
|---|---|---|
| Judge | Decide whether formal verification is worth adopting, whether a tool fits the scenario, and where a "passed" report is trustworthy | The limits of testing, assertion scope, contract placement, the solver's three answers, causes of unknown, the capability boundaries of solver families, the applicability limits of static analysis, the dependent-type trade-off |
| Read | Read other people's proofs and verification reports and spot holes in the argument | Negating and flipping quantifiers, elimination and projection, conjunctive normal form and search, the two-layer split and its prohibitions, bit-vectors and two arithmetic semantics, symbolic execution, SSA, loop invariants, abstract interpretation and widening, aliasing, separation logic |
| Build | Write a minimal runnable verification script and know why each step is there | Z3 example scripts, elimination code, DPLL (Davis–Putnam–Logemann–Loveland), path condition generation, proof cache strategy design |

The first layer's value is routinely underestimated. For most engineering teams, building a verifier is not a requirement; the common need is judging how far to trust a verification report and whether formal methods fit the problem domain at hand. That is the first layer, and it has the lowest entry cost.

## Three reading routes

- **Judgment track (for architects and tech leads)**: start with the limits of testing, then move through what assertions cannot say, where to place contracts, the solver's three answers, the boundaries of solver families, and finally the dependent-type route and what static analysis is good and bad at. At the end you understand the tool landscape and can grade how much to trust a verification verdict.

- **Hands-on track (for developers who want to practice)**: read in publishing order. The articles build on each other: problem first, then machinery, then engineering. Skipping ahead tends to leave you with conclusions and no derivations.

- **Limits track (for readers interested in what formal methods cannot do)**: prioritize the material around unknown answers, then extend into the boundary of automation, that is, where automatic solving stops being feasible and manual proof takes over. Cheap automation is limited in what it can express; that trade-off gets its full discussion in the last two articles.

## Series contents

### Part 1 · Mindset (6 articles)

- [(1) Test boundaries and the universal claim](/articles/verification-01-tests-green-prod-crashes/)
- [(2) From assertions to proofs](/articles/verification-02-is-assert-enough/)
- [(3) Preconditions and postconditions](/articles/verification-03-where-preconditions-go/)
- [(4) Negating the claim and searching for a counterexample](/articles/verification-04-prove-you-cannot-be-wrong/)
- [(5) Verifying a function with a few lines of code](/articles/verification-05-ten-lines-no-overflow/)
- [(6) How to judge whether a verification result is trustworthy](/articles/verification-06-when-solver-says-unknown/)

### Part 2 · Principles (8 articles)

- [(7) Eliminating inequalities and proving unsatisfiability](/articles/verification-07-not-one-value-tried/)
- (8) Choosing integer, floating-point, and bignum semantics
- (9) Writing constraints in conjunctive normal form
- (10) Boolean abstraction and the split with theory solvers
- (11) Bit-vector arithmetic and decidability
- (12) Mixing two arithmetic semantics, and separating them
- (13) Three causes of false passes, and how to spot them
- (14) Five families of solvers, and picking one

### Part 3 · Engineering (5 articles)

- (15) Symbolic execution, assignment, and path conditions
- (16) SSA and renaming assignments
- (17) Loop invariants, and why termination counts separately
- (18) Dependency summaries and incremental caching
- (19) Modeling aliasing, global state, and environment effects

### Part 4 · Other Routes and Wrap-up (3 articles)

- (20) Writing specifications into types
- (21) What kind of conclusion static analysis gives
- (22) Splitting the work between proofs and tests

## What you need before starting

Readers need only basic Boolean logic (conjunction, disjunction, negation, implication), the ability to read C-style code, and the knowledge that machine integers have a range. No calculus, and no prior course in discrete mathematics. Wherever a formal construction appears, a runnable example and an intuitive explanation come with it, and no reader is asked to carry out a complex derivation alone. Every symbol and abbreviation is introduced with its full name and a short note.

## In the end

Finishing the series does not hand us the unconditional confidence that "the program has no defects." The sturdier gain is a disciplined framework for evaluation: knowing exactly which assumptions a verification conclusion leans on, and under what conditions it stops holding. For engineering decisions, that grip on premises and boundaries is worth more than unconditional certainty.

## Further reading

- Dijkstra, E. W. [*The Humble Programmer*](https://doi.org/10.1145/355604.361591). 1972 Turing Award Lecture.
- de Moura, L., Bjørner, N. [*Z3: An Efficient SMT Solver*](https://doi.org/10.1007/978-3-540-78800-3_24). TACAS, 2008.

## Shared glossary

| Term | Meaning |
|---|---|
| program verification | prove that a program meets its specification for all inputs |
| contract | precondition plus postcondition |
| verification condition (VC) | the obligation computed automatically from code and contract |
| theory | the inference rules of a domain such as integers, arrays, or bit-vectors |
| bit-vector | fixed-width integers, which wrap |
| invariant | a property that holds every time the loop head is reached |
| variant | a quantity that strictly decreases each round, ensuring termination |
| frame condition | which locations a call is allowed to modify |
| trusted base | the part whose bugs sink every verification verdict |
| metalanguage | the layer used to talk about a programming language |
| abstract domain | a representation that compresses value sets into shapes like intervals or polyhedra |
| widening | when the endpoints keep moving outward, push them to infinity; precision traded for termination |
| narrowing | pull the widened result back down along the program's own constraints, recovering some precision |
| fixpoint | the iteration step where nothing changes anymore; the analysis result is exactly that |

The terms above are used consistently across the articles.
