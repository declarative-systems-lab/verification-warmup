# Service Mesh Config Verification Warm-up

Verify Istio-style routing configurations with Z3 before they reach the cluster. Misconfiguration is the second most common cause of service failures \[1\]; most bugs arise from *interactions between resources* that schema linters cannot catch \[2\].

**Background reading** (do this first if Istio is new to you):
- [Istio traffic management concepts](https://istio.io/latest/docs/concepts/traffic-management/)
- [Istio traffic management tasks](https://istio.io/latest/docs/tasks/traffic-management/)
- [MeshTest (Liu et al., OSDI '24)](https://www.usenix.org/conference/osdi24/presentation/liu-feilong) (the paper motivating this warm-up [2])

---

## Step 1: Read the example config

Read `examples/mesh.yaml` and `examples/policy.yaml`. Make sure you understand what they express before touching any code.

```yaml
# examples/mesh.yaml
services:
  - name: frontend
    subsets: [stable]
  - name: checkout
    subsets: [v1, v2-stable]
  - name: payment
    subsets: [stable]
  - name: auth
    subsets: [stable]

routes:
  - host: checkout
    rules:
      - match:
          headers:
            x-beta: "true"
        destination:
          service: checkout
          subset: v2-stable
      - destination:          # no match block = catch-all
          service: checkout
          subset: v1

  - host: payment
    rules:
      - match:
          headers:
            x-internal: "true"
        destination:
          service: payment
          subset: stable
      - destination:          # unauthenticated → auth, not payment
          service: auth
          subset: stable
```

`services` declares each microservice and its subsets (named pod groups). `routes` defines VirtualService-style forwarding rules for each host. Rules are evaluated **top-to-bottom; first match wins.** A rule with no `match` block is a catch-all.

```yaml
# examples/policy.yaml
isolation:
  - name: payment-requires-auth
    deny:
      from: frontend
      to: payment
```

`isolation` entries are security invariants: the verifier checks that no header combination can route traffic from `from` directly to `to`.

**Trace these requests before writing any code:**

1. Request to `checkout` with `x-beta: true`. Which rule fires? Which subset?
2. Request to `checkout` with no headers. Which rule fires?
3. Request to `payment` with no headers. Where does it end up? Does it violate the policy?
4. What if the `v2-stable` subset in `services` is renamed to `v2-canary` but the route still says `subset: v2-stable`?
5. Add a rule `match: {x-beta: true, x-internal: true}` → `checkout:v1` between rule 0 and the catch-all. Can it ever fire?

---

## Step 2: The three bugs

**route_gap**: a request exists that matches no rule and gets a silent 503. Note: two rules matching `x-beta: "true"` and `x-beta: "false"` cover all requests without a catch-all. A structural check would wrongly flag this.

**rule_shadowed**: a rule can never fire because an earlier rule always preempts it. Rule 1 matching `x-beta AND x-internal` is dead if rule 0 already matches `x-beta` alone.

**isolation violated**: some combination of headers routes traffic to a forbidden destination.

---

## Step 3: Encode in Z3

Model each request as Z3 `Bool` variables (one per header) that the solver assigns freely:

```python
from z3 import Bool, Not, And, If, BoolVal, IntVal, Solver, sat, unsat

hvars = {
    'x-beta':     Bool('x_beta'),
    'x-internal': Bool('x_internal'),
    'x-canary':   Bool('x_canary'),
}
```

A match block translates directly: `{x-beta: "true"}` → `x_beta`, `{x-beta: "false"}` → `Not(x_beta)`, multiple headers → `And(...)`, no match block → `BoolVal(True)`.

**route_gap (worked example).** Assert the gap exists, then negate it as the tracked constraint:

```python
conds = [match_condition(rule, hvars) for rule in route['rules']]
gap_exists = And([Not(c) for c in conds])

solver.assert_and_track(Not(gap_exists), f"route_gap:{route['host']}")

# Find the concrete gap request separately:
gap_solver = Solver()
gap_solver.add(gap_exists)
if gap_solver.check() == sat:
    m = gap_solver.model()   # m[x_beta], m[x_canary], etc.
```

**rule_shadowed (your turn).** For rule j to be reachable, there must exist a request matching rule j that does not match any earlier rule. What does it mean for that condition to be unsatisfiable?

**isolation (your turn).** Think of the routing rules as a function from header values to a destination service. Z3's `If` can encode that function. Once you have a symbolic destination expression, how do you assert a service is never reached?

> Why not enumerate all 8 header combinations? You can here. In production, rules match URI prefixes and integer ranges; Z3 handles those in the same encoding but enumeration breaks down.

---

## Step 4: Implement

- **`model.py`**: implement `create_model(mesh, policy)`, use `assert_and_track` throughout
- **`checker.py`**: implement `check_config(mesh_path, policy_path)`, use `unsat_core()` to name failures; for isolation violations include the concrete counterexample headers
- **`tests/`**: pass all five tests, add `test6` covering a failure mode not in the existing five

| Test | What it exercises |
|------|-------------------|
| test1 | `x-beta: "true"` + `x-beta: "false"`: exhaustive? |
| test2 | `x-beta: "true"` + `x-canary: "true"`: gap when both absent? |
| test3 | `x-beta AND x-internal` after `x-beta` alone: can the later rule fire? |
| test4 | Catch-all on `payment` routes to `payment:stable`: isolation holds? |
| test5 | Multi-service config with explicit `auth` redirect |

```bash
pip install z3-solver pyyaml
python checker.py tests/test1/mesh.yaml tests/test1/policy.yaml
```

---

## Z3 reference

| Concept | Meaning |
|---|---|
| `Bool('x')` | Symbolic boolean (a header variable) |
| `If(cond, a, b)` | Z3 conditional (one routing rule) |
| `assert_and_track(expr, 'name')` | Named constraint; `'name'` appears in unsat core if violated |
| `solver.check()` | `sat` or `unsat` |
| `solver.model()` | Concrete assignment on `sat` |
| `solver.unsat_core()` | Violated constraint names on `unsat` |

- [Z3 Python tutorial](https://microsoft.github.io/z3guide/programming/Z3%20Python%20-%20Lean%20but%20Mean/)
- [z3-solver API docs](https://z3-solver.readthedocs.io/en/latest/)

---

## Submission

PR with `model.py`, `checker.py`, `tests/` (all 5 + `test6`), and `CUSTOM_TEST.md`:

```markdown
# Custom Test: [name]
## What does it verify?
## Why does it matter?
## Expected result
```

---

## References

\[1\] Sun et al. "Detecting Configuration Errors in Cloud Systems." *ESEC/FSE '23*. ACM, 2023.

\[2\] Liu, Pan, Lu. "MeshTest: Automated Configuration Testing for Distributed Microservice Applications." *OSDI '24*. USENIX, 2024.
