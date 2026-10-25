# Capital One photography guideline

<!--
How to use this file (for any brand):
- Keep the section headings and element ids; change the text to describe your brand.
- Brand story: who you are and what your photos should say. Used to judge brand_fit.
- Visual elements: how photos are shot. Content rules: what is in them.
- Level: must (a failure rejects the photo), should (a failure sends it to review),
  flag (can only send it to review).
- Limit lines are optional cutoffs on measurements made by code before any AI
  call. Without them the pipeline's defaults apply. Edit a value to change it,
  or write "- Limit: <measurement> off" to switch a default off.
  Measurements: brightness, shadow_share, highlight_share, contrast, sharpness,
  noise_sigma, clutter, colorfulness.
  The limits below are the pipeline's defaults (chosen from Capital One's own
  Do and Don't examples), shown here so they are easy to edit.
-->

- Brand: Capital One
- Version: 2
- Date: 2026-10-22

## Brand story

Capital One's mission is to change banking for good: banking can be done better,
by helping customers succeed and reach financial well-being. Photography lets
people see themselves in the brand. Without a word, the right photo says
"We see you. We know you. We get you."

Our work isn't just transactions and swipes; it's real life. Our customers are
people of every age, gender, race, ethnicity, family makeup, geography,
interest, stage of life and financial situation, and our photos show them living
their everyday lives: at home, at work, with family and friends, cooking and
eating, shopping, traveling, dining out, and at music and sports events. The
brand also offers premium travel, dining and entertainment experiences.

Our photos feel bright, natural, genuine and optimistic, never gloomy, cold,
aggressive or corporate. We favor humanity and simplicity over technology:
devices appear sparingly, and people are not shown staring at or smiling at
their phones and laptops. Card products appear in authentic transaction moments
or isolated on simple backgrounds. Places and details support a lifestyle story
(travel, dining, an experience); they are not the story on their own.

Keywords our creatives search for: authentic, aesthetic, carefree, bright, boho,
natural, genuine, family, premium, minimalist, lifestyle, casual, candid.

## Photo types

- Lifestyle: vibrant, cinematic photos of real people in real-life moments; the bulk of brand imagery
- Portraiture: photos that capture a person's character; looking off camera or direct eye contact are both allowed
- Still life: objects in realistic settings with perfectly imperfect styling
- Environment: outdoor landscapes, interiors and architecture that give a sense of time and place, used as supporting imagery
- Product: card or digital products, in authentic transactional moments or isolated on white or shape backgrounds
- Texture: mood-setting imagery, often a background for type, that references the color palette

## Visual elements

### focal_point: Clear focal point
- Level: must
- Applies to: all
- Pass: there is one clear focal point that captures attention; framing, lighting, focus and color lead the eye to it
- Fail: no clear focal point; the eye wanders across an evenly busy or empty scene with nothing to rest on

### lighting: Bright, natural lighting
- Level: must
- Applies to: all
- Pass: bright, natural light that makes the scene easy to see and understand; studio light is fine when it looks natural and bright
- Fail: harsh or forced contrast, unnatural or colored light, a filter or color cast laid over the scene
- Tolerance: deliberate warmth or soft window light that still looks true to life

### exposure: Well-lit exposure
- Level: must
- Applies to: all
- Pass: a well-lit scene with few dark shadows and highlights that keep their detail
- Fail: a dark or dim photo, large areas of deep shadow, or an overexposed photo with blown-out highlights
- Limit: brightness fail_below 0.392
- Limit: shadow_share fail_above 0.151

### sharpness: Crisp detail
- Level: must
- Applies to: all
- Pass: the subject and key details are crisp, readable and recognizable
- Fail: the subject is soft, out of focus, blurred by motion, or noisy and grainy
- Tolerance: a little background blur, as long as every element stays readable and recognizable

### depth_of_field: Natural depth of field
- Level: should
- Applies to: all
- Pass: a clear subject with a background that stays recognizable
- Fail: an awkward, very shallow depth of field or heavy background blur that over-emphasizes one detail and hides the context
- Tolerance: a little background blur

### composition: Balanced composition on the grid
- Level: should
- Applies to: all
- Pass: a balanced image with a sense of alignment; the subject and main lines sit on a grid that divides the frame in halves and quarters
- Fail: an unbalanced frame that lacks alignment, with the weight piled to one side or elements placed at random

### perspective: Eye-level perspective
- Level: should
- Applies to: all
- Pass: an eye-level view that is easy to understand; sweeping environmental shots stay close to eye level; aerial shots look straight down on the subject
- Fail: odd or extreme angles that distort proportions, such as a steep low or high angle, a distorted wide-angle or fisheye view, or an aerial shot taken at a strong slant

### color: Natural, harmonious color
- Level: should
- Applies to: all
- Pass: natural colors in a simple, harmonious palette; any brand color is applied subtly and deliberately
- Fail: noticeably off-brand or overly saturated colors, clashing or jarring combinations, or a brand color forced onto the scene
- Tolerance: a color edited slightly darker or lighter than the actual color so it looks natural under the photo's lighting
- Limit: colorfulness fail_above 56

### environment: Open, simple setting
- Level: should
- Applies to: lifestyle, portraiture, still life, environment
- Pass: an open, bright and airy setting that is easy to understand, styled with thoughtful, simple details that add to the story
- Fail: unnecessary clutter, a crowded feel, unrelated details, or complex styling that overcomplicates the message

### natural_editing: Natural, minimal editing
- Level: must
- Applies to: all
- Pass: retouching is minimal and realistic; any recolored area keeps its fabric, texture and dimension and has clean edges
- Fail: an opaque color that flattens detail, remnants of old colors or messy mask lines, smudges or leftover marks from removed objects, or extensive compositional changes such as altered anatomy, changed poses or expressions, extra body parts, or an unrealistic or physically impossible setting
- Tolerance: recoloring clothing, removing non-essential objects, and slight changes to lighting and texture, as long as the result looks natural

### authentic_moment: Authentic, real moment
- Level: should
- Applies to: lifestyle, portraiture
- Pass: a real, candid moment with genuine details and style that reflect a strong sense of personal identity
- Fail: an overly posed moment, especially people smiling or laughing while looking at their phones or laptops
- Tolerance: devices may appear when used sparingly and naturally

## Content rules

### brand_fit: Fits the brand story
- Level: must
- Applies to: all
- Pass: the photo tells a real-life story the brand's customers could see themselves in, as described in the Brand story: people in everyday moments, a product in an authentic moment, or a place or detail that clearly supports a travel, dining or experience story
- Fail: the photo has no connection to the Brand story, such as a scene with no human or lifestyle context that could not support a travel, dining or experience story, a subject the brand would not show, or a mood the Brand story rules out (gloomy, cold, aggressive or corporate)
- Tolerance: landscapes, interiors and details pass when they clearly suggest travel, dining or an experience the brand's customers would have

### no_illustration_overlay: No illustration on photos
- Level: must
- Applies to: all
- Pass: a photograph with no drawn or illustrated elements on it
- Fail: illustration, drawings or graphic doodles overlaid on the photo or interacting with the people or objects in it

### no_ai_imagery: No AI-generated imagery
- Level: flag
- Applies to: all
- Pass: a real photograph with no signs of being generated by AI
- Fail: signs the image was generated by AI, such as malformed hands or anatomy, impossible physics, or garbled details

## Not checkable from one image

- Photos are placed full-bleed or inside rectangles and squares, never inside circles, half-circles or rounded-corner rectangles
- Color creates rhythm and repetition across campaign imagery, without leaning heavily on a single color across a campaign
- Color hierarchy and contrast within a finished layout that pairs a photo with brand colors and type
- Imagery across a body of work represents customers of every age, gender, race, ethnicity, family makeup, geography, interest, stage of life and financial situation
- Live event photos may fall outside the lighting and perspective rules when staging is not possible
- Choosing photography rather than illustration for a message, and sourcing or licensing stock
- Shapes are welcome only in custom shoots and must be integrated naturally

## Judging policy

Be strict: a photo that shows a failure only mildly still fails that element,
unless the element's tolerance allows it. Judge brand_fit against the Brand
story and every other element against its own Pass and Fail. Judge only what is
visible in the photo. Do not infer anyone's race, gender, age or other protected
traits.
