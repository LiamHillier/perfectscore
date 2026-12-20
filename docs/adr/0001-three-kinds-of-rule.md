# Three kinds of rule: Field rules, Judgement rules and Guarantees

A Client's rules must change without a code change, because a second stage of the paid test brings an unseen Client and changes rules live. We split rules three ways. Field rules are declarative entries in the Client's rules file (a field, an operator from a fixed set, a value, an outcome, a reason) and are decided exactly in code. Judgement rules are plain sentences in the same file that the Decider applies, returning the rule it applied and a one-line reason. Guarantees are fixed in code for every Client and no rules file can switch them off.

## Considered Options

- **A simple per-Client config with rule checks hard-coded.** Rejected: a new kind of rule would need code during a live session.
- **Every rule as a plain sentence judged by the model.** Rejected: it puts a model in charge of exact checks such as postcode ranges, in a regulated area where every skip must be explainable and repeatable.

## Consequences

A rule that fits no Field rule operator is added as a Judgement rule, so it costs a model call per Prospect and is not perfectly repeatable. When the Decider is unsure, the Prospect goes to a person as a Hand-off.
