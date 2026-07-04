#!/usr/bin/env python3
"""Checker for service mesh routing configuration verification."""
import sys
import yaml
from z3 import sat
from model import create_model


def check_config(mesh_path, policy_path):
    """
    Check whether a service mesh routing config satisfies all constraints.

    Args:
        mesh_path:   path to mesh.yaml
        policy_path: path to policy.yaml

    Returns:
        (result, message)
        result:  'PASS' or 'FAIL'
        message: human-readable explanation.
                 On PASS: confirm which constraints were checked.
                 On FAIL: name the specific constraint(s) that are violated,
                          using solver.unsat_core() — don't just say "invalid config".
    """
    with open(mesh_path) as f:
        mesh = yaml.safe_load(f)
    with open(policy_path) as f:
        policy = yaml.safe_load(f)

    solver = create_model(mesh, policy)

    # TODO: call solver.check()
    # On sat:   return ('PASS', message) — list the constraints that were verified
    # On unsat: return ('FAIL', message) — use solver.unsat_core() to name which
    #           constraint(s) failed; include the concrete counterexample for
    #           isolation violations if the solver model provides one
    raise NotImplementedError("TODO: implement check_config")


def main():
    if len(sys.argv) != 3:
        print("Usage: python checker.py <mesh.yaml> <policy.yaml>")
        sys.exit(1)

    result, message = check_config(sys.argv[1], sys.argv[2])
    print(message)
    sys.exit(0 if result == 'PASS' else 1)


if __name__ == '__main__':
    main()
