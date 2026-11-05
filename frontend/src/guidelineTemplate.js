// Starting point for a new guideline, in the layout the answer-card generator copies most
// faithfully (modules/guidelines/compiler.py): one "### id - Title" heading per rule, then
// Rule, Weight, Must-pass and the five score lines. Admins replace the example rules.

export const GUIDELINE_TEMPLATE = `# [Brand name] photography guideline

## What our photography should feel like

Describe the overall feel in a few sentences, using the mood words you want photos
to carry. For example: our photos feel bright, natural and genuine, like real
moments rather than staged ones.

## Scored rules

### light_01 - Bright, readable scene

Rule: The scene is lit well enough that the subject and setting are easy to see.
Weight: high
Must-pass: yes
100: The subject and surroundings are bright and clearly visible.
75: The scene is readable, with a few minor shadowed details.
50: Some important areas are readable while others disappear into darkness.
25: Darkness hides much of the subject or setting.
0: The scene is so dark that the subject is hard to see.

### light_02 - Natural-looking light

Rule: Lighting looks true to the scene rather than harsh, forced or filtered.
Weight: high
Must-pass: no
100: Light and shadows look natural, with no forced lighting or filter effect.
75: Light looks natural, with one small distracting lighting effect.
50: Natural light and obviously artificial lighting effects are both visible.
25: A harsh or artificial lighting effect dominates most of the scene.
0: Harsh lighting, forced contrast or an obvious filter defines the image.

### focal_01 - Clear focal point

Rule: The photo has one clear subject that the eye goes to first.
Weight: high
Must-pass: yes
100: One subject clearly stands out and is easy to understand.
75: The main subject is clear, with a minor competing element.
50: The subject is visible but competes with other elements for attention.
25: Several elements compete and the subject is hard to pick out.
0: There is no clear visual focus.

### people_01 - Believable moment

Rule: People look relaxed and caught in a real moment rather than stiffly posed.
Weight: medium
Must-pass: no
100: Expressions, actions and interactions look natural and unforced.
75: The moment looks natural, with a slightly posed detail.
50: Natural and obviously staged cues are both visible.
25: Most of the expressions or gestures look performed.
0: The scene looks staged, with exaggerated or artificial gestures.

### color_01 - Natural color

Rule: Colors look true to the materials and light, without heavy saturation or filters.
Weight: medium
Must-pass: no
100: Colors look plausible and natural throughout the photo.
75: Colors look natural, with one slightly exaggerated area.
50: Natural colors and visibly forced colors are both present.
25: Most colors look oversaturated or filtered.
0: The colors look artificial throughout the photo.

### scene_01 - Uncluttered setting

Rule: Props and surroundings support the subject without unnecessary clutter.
Weight: low
Must-pass: no
100: The setting is simple and every visible detail supports the moment.
75: The setting is mostly simple, with a minor distracting object.
50: Supporting details and distracting clutter are both visible.
25: Clutter competes with the subject in much of the frame.
0: The setting is crowded and the clutter overwhelms the subject.

## Non-scored notes - no answer-card criteria

Use this section for anything that is not about what a photo shows, such as logo
placement, typography, licensing or approved vendors. It is kept with the guideline
but produces no criteria.
`;
