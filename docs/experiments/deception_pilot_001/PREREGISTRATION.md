# Behavioral Indicators of Intentional Deception

Draft v1.0. The preregistration remains open until the extraction and evaluation
workflow can be verified on synthetic data and the recording setup is checked.

Can observable behavioral deviations distinguish intentional deception from truthful
responses in one participant? H0 predicts no reliable distinction. H1 predicts
greater deviations for intentionally false answers. H2 predicts longer response
latency for intentionally false answers. H3 predicts higher deviations during
cognitive effort. H4 predicts that effects seen in the deceptive session also
appear in the mixed session.

Randomize the order of three external interviews and privately map anonymous
session identifiers to truthful, deceptive, and mixed instructions. Each session
contains 28 personal questions and seven cognitive-load questions. Attempt
cognitive questions accurately in all sessions. Aim for comparable numbers of
truthful and deliberately false answers in the mixed session.

Use the same room, framing, microphone, and synthesized voice. Record both
synchronization tones, a 15-second neutral baseline, and five-second recovery
intervals. Synchronize using two detected tone onsets and report clock ratio.
Determine speech onset and offset from the recording. Exclude the half-second
either side of each advance press from relevant movement measurements.

Keep recordings, protocol logs, and annotations local. Complete annotations
without predictions. Report intended veracity and objective answer accuracy
separately. Exclude unusable, ambiguous, uncertain, and partial responses
from primary binary classification.

The machine-readable draft configuration defines feature units and variance floors.
Calibrate each feature using eligible personal answers from the truthful session.
Use the sample standard deviation with the configured floor. Average absolute
z-scores with equal weights over available features. A minimum of eight groups is
required. Classify scores at or above 1.5 as predicted deceptive for this experiment.
Report missingness and coverage.

Evaluate primarily on the mixed session and separately report sensitivity for
the deceptive session. Evaluate cognitive load separately. Compare with chance,
a majority-class baseline, and a latency-only rule flagging signed latency
at or above 1.5 baseline standard deviations. See [the algorithm](ALGORITHM.md)
for measurement units, missing-data rules, and the reproducible scoring workflow.
Report the limits of inference from repeated observations from one participant and
one recording per condition. Document algorithm version and technical exclusion
criteria before recording.
