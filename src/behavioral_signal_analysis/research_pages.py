"""Read-only experiment pages. Private session data is outside these routes."""

from .algorithms.behavioral_deviation import CONFIG

OVERVIEW = """
<section><h2>Overview</h2><p>Explore how facial activity, body movement, and speech
change over time in recorded interviews. Use the video library to review individual
recordings or visit the research section for controlled experimental protocols.</p></section>
<section><h2>How measurements are generated</h2><p>Frame-level face and pose estimates
provide facial activity, gaze, head motion, and posture measurements. Audio analysis
estimates vocal features and aligns speech transcripts to the video timeline.</p></section>
<section><h2>Limitations</h2><p>Behavioral changes can reflect cognitive effort, emotion,
camera position, recording quality, or individual habits. A detection alone cannot
establish deception.</p></section>
"""

EXPERIMENT_PATH = "/experiments/" + CONFIG["id"]
EXPERIMENT_LIST = f"""
<section><h2>Research Experiments</h2>
<p><a href="{EXPERIMENT_PATH}">{CONFIG['title']}</a></p>
<p>A single-participant pilot comparing truthful, intentionally deceptive, and
cognitively demanding responses.</p>
<dl><dt>Status</dt><dd>{CONFIG['status']}</dd><dt>Recording sessions</dt><dd>0 of 3 planned</dd>
<dt>Observations</dt><dd>0 of 105 planned</dd><dt>Algorithm</dt><dd>{CONFIG['version']}</dd>
<dt>Date initiated</dt><dd>Pending</dd></dl></section>
"""

PILOT = f"""
<section><h2>{CONFIG['title']}</h2><p>Single-participant exploratory pilot.</p>
<p>Three externally recorded interviews in randomized order, with seven questions
each on personal facts, preferences, autobiographical memory, emotionally engaging
topics, and cognitive load. The participant always attempts cognitive-load questions
accurately. A neutral baseline begins each session.</p></section>
<section><h2>Research hypotheses</h2>
<p>Can behavioral deviations distinguish intentionally deceptive and truthful responses?</p>
<ul><li>H0. Scores do not reliably distinguish deliberate falsehoods from truthful responses.</li>
<li>H1. Intentionally deceptive responses show greater average deviation.</li>
<li>H2. Intentionally deceptive responses show longer average response latency.</li>
<li>H3. Cognitive effort increases deviation without intentional deception.</li>
<li>H4. Differences seen in the deceptive session also appear in the mixed session.</li></ul>
</section>
<section><h2>Methodology</h2><p>Seeded question selection preserves category balance.
The truthful session establishes calibration using 28 personal responses. The mixed session is the
primary evaluation set. The fully deceptive session provides a secondary sensitivity check.</p>
<p>The draft score averages the absolute standardized deviations across available features.
It requires at least eight features. The experimental threshold is 1.5.</p>
<p>One participant and one recording per condition limit generalization and leave session
effects entangled with response conditions.</p></section>
<section><h2>Recording Sessions</h2><p>No pilot recordings have been imported.</p></section>
<section><h2>Results</h2><p>Results will be available after data collection and evaluation.</p></section>
<section><h2>Conclusions</h2><p>Pending evaluation and researcher interpretation.</p></section>
"""
