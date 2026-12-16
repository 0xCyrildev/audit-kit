# __ID__: __TITLE__

**Severity:** __High__ · **Component:** `__file.sol__` · **Commit:** `__commit__`

## Summary

__What is wrong, in two or three sentences, and who is hurt.__

## Root cause

- `__file.sol:LINE__` __what the code does__
- `__file.sol:LINE__` __why that is wrong__

## Impact

__Concrete: funds lost or locked, who loses them, how much, and what preconditions the attacker needs. Keep impact separate from likelihood.__

## PoC

- `pocs/__MyPoC.t.sol__`
  - `__testExploitA__` → `__MARKER_A__`
  - `__testExploitB__` → `__MARKER_B__`
  - `__testControl__` (control): __what does not happen once the precondition is removed__

## Recommendation

__The fix.__

## Why it is in scope

__No privileged role needed / not best-practice / real value at risk. Address the exclusion list directly.__
