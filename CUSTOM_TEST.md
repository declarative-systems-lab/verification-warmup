# Custom Test Template

When you create your own test case in `tests/test_custom/`, write a brief `CUSTOM_TEST.md` in that directory explaining your test.

## Example

```markdown
# Custom Test: CPU Exhaustion

## What does this test verify?
Tests that gang scheduling fails when total CPU requirements exceed a single node's capacity.

## Why is this case important?
The 5 given tests check GPU and memory constraints, but CPU is equally critical for distributed training. A job with sufficient GPUs and memory can still fail if CPU cores are oversubscribed.

## Expected result
FAIL — 8 workers × 4 cores = 32 cores needed, but max node has 16 cores
```

That's all. Keep it short and specific.
