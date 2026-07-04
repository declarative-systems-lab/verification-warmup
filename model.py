"""Z3 model for service mesh routing verification."""
from z3 import *


# The known request headers in the model. Each is a Z3 Bool: True means the
# header is present with the specified value ("true"), False means absent or
# set to any other value ("false").
KNOWN_HEADERS = ["x-beta", "x-internal", "x-canary"]


def header_var(name):
    """Return a Z3 Bool variable for the given header name."""
    return Bool(name.replace("-", "_"))


def match_condition(rule, hvars):
    """
    Translate a rule's 'match' block into a Z3 boolean expression.

    A rule with no 'match' block is a catch-all: returns BoolVal(True).
    A rule with headers: {x-beta: "true"} returns hvars['x-beta'].
    A rule with headers: {x-beta: "false"} returns Not(hvars['x-beta']).
    Multiple headers in one match block are ANDed together.

    Args:
        rule:  one rule dict from mesh.yaml
        hvars: dict mapping header name → Z3 Bool variable

    Returns:
        Z3 boolean expression representing when this rule matches
    """
    if 'match' not in rule:
        return BoolVal(True)  # catch-all

    clauses = []
    for header, value in rule['match'].get('headers', {}).items():
        var = hvars[header]
        clauses.append(var if value == "true" else Not(var))

    return And(clauses) if len(clauses) > 1 else clauses[0]


def create_model(mesh, policy):
    """
    Verify that a service mesh routing config satisfies three constraint families.

    Args:
        mesh:   dict from mesh.yaml — has:
                  'services': list of {name: str, subsets: [str]}
                  'routes':   list of VirtualService-style entries:
                              {host: str,
                               rules: [{match?: {headers: {k: "true"|"false"}},
                                        destination: {service: str, subset: str}}]}
        policy: dict from policy.yaml — has:
                  'isolation': list of {name: str, deny: {from: str, to: str}}

    Returns:
        solver: Z3 Solver with all constraints added via assert_and_track
                so unsat_core() returns the names of violated constraints.

    -------------------------------------------------------------------------
    The three constraint families
    -------------------------------------------------------------------------

    All three constraints require symbolic reasoning over request headers.
    A request is modeled as a tuple of Z3 Bool variables — one per known
    header. The solver can assign these freely, representing any request
    the mesh might receive.

    CONSTRAINT 1 — route_gap
        A VirtualService has a "gap" if there exists a request (a specific
        assignment of header values) that no rule matches. Requests that
        fall into the gap have no destination and return 503 silently.

        A structural check (look for a rule with no 'match' block) gives
        false positives: two rules matching x-beta="true" and x-beta="false"
        together cover all requests despite having no explicit catch-all.
        Only symbolic reasoning can determine whether the union of all match
        conditions is exhaustive.

        Encoding: assert that a gap EXISTS, then check satisfiability.
        If SAT, the model gives the concrete header values that fall through.

            hvars = {h: header_var(h) for h in KNOWN_HEADERS}
            conds = [match_condition(rule, hvars) for rule in route['rules']]

            # A request falls through if no rule matches
            gap_exists = And([Not(c) for c in conds])

            # Assert the NEGATION: no gap should exist
            solver.assert_and_track(
                Not(gap_exists),          # i.e., Not(And(Not(c0), Not(c1), ...))
                f"route_gap:{route['host']}"
            )

        If this constraint ends up in the unsat core, it means a gap exists.
        To show the student a concrete counterexample, separately check:

            gap_solver = Solver()
            gap_solver.add(gap_exists)
            if gap_solver.check() == sat:
                m = gap_solver.model()   # m[hvars['x-beta']] etc. give the gap request

    CONSTRAINT 2 — rule_shadowed
        A routing rule is "shadowed" if it can never fire: every request
        that satisfies its match condition also satisfies an earlier rule's
        condition, so the earlier rule always preempts it.

        Encoding: for rule j, ask whether there is ANY request that matches
        rule j but does NOT match any rule before it. If UNSAT, rule j is
        permanently shadowed and can never execute.

            for j, rule in enumerate(route['rules']):
                if j == 0:
                    continue  # first rule cannot be shadowed
                cond_j = match_condition(rule, hvars)
                earlier_conds = [match_condition(route['rules'][i], hvars)
                                 for i in range(j)]

                # Can rule j fire? Assert: rule j matches AND no earlier rule matches
                can_fire = And(cond_j, And([Not(c) for c in earlier_conds]))

                # Assert the NEGATION: rule j must be able to fire
                solver.assert_and_track(
                    Not(Not(can_fire)),   # simplifies to: can_fire must be satisfiable
                    f"rule_shadowed:{route['host']}:rule{j}"
                )

        Important: assert_and_track requires a Z3 formula, not a satisfiability
        query. The trick is to assert that the rule CAN fire as a constraint.
        If the solver finds the overall system unsat and this constraint is in
        the core, it means can_fire is unsatisfiable — i.e., the rule is shadowed.

        Alternatively, check each rule independently with a separate Solver:

            fire_solver = Solver()
            fire_solver.add(can_fire)
            shadowed = (fire_solver.check() == unsat)
            solver.assert_and_track(BoolVal(not shadowed),
                                    f"rule_shadowed:{route['host']}:rule{j}")

    CONSTRAINT 3 — isolation
        For each policy `deny: {from: A, to: B}`, no combination of request
        headers should route traffic to service B via the VirtualService for
        host B. Encode routing as a nested If-then-else over header variables,
        then assert the forbidden destination is unreachable.

            svc_ids = {s['name']: i for i, s in enumerate(mesh['services'])}

            # Build routing expression for the VirtualService targeting host B
            # Rules are evaluated top-to-bottom; first match wins.
            # Start from the last rule and fold backwards into nested If:
            #
            #   dest = If(cond_0, dest_0,
            #          If(cond_1, dest_1,
            #             ...))
            #
            # (If the last rule has no match, it's the catch-all base case.)

            rules = route['rules']
            dest_expr = IntVal(svc_ids[rules[-1]['destination']['service']])
            for rule in reversed(rules[:-1]):
                cond = match_condition(rule, hvars)
                d    = svc_ids[rule['destination']['service']]
                dest_expr = If(cond, IntVal(d), dest_expr)

            solver.assert_and_track(
                dest_expr != svc_ids[policy_entry['deny']['to']],
                f"isolation:{policy_entry['name']}"
            )

    -------------------------------------------------------------------------
    Starter outline — fill in each section
    -------------------------------------------------------------------------

    svc_ids = {s['name']: i for i, s in enumerate(mesh['services'])}
    hvars   = {h: header_var(h) for h in KNOWN_HEADERS}

    solver = Solver()

    for route in mesh['routes']:
        rules = route['rules']

        # Constraint 1: route_gap
        # TODO

        # Constraint 2: rule_shadowed
        # TODO

    # Constraint 3: isolation
    # Build a routing expression for each relevant VirtualService, then
    # assert the forbidden destination is unreachable.
    # TODO

    raise NotImplementedError("TODO: implement create_model")
    """
    raise NotImplementedError("TODO: implement create_model")
