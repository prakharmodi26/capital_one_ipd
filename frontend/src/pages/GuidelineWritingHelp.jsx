/** Collapsed guidance above the guideline editor: how to write text that becomes a good answer card. */
export function GuidelineWritingHelp() {
  return (
    <details className="guideline-help">
      <summary>How to write a guideline that makes a good answer card</summary>
      <p className="small">
        The answer card is generated from this text. The closer the text is to the layout below, the more of it is
        copied into the card word for word, and the less you have to fix by hand. &ldquo;Insert template&rdquo; fills the
        editor with an example in this layout.
      </p>
      <ol className="small">
        <li>
          <strong>One rule per visible thing.</strong> Each rule judges one thing you can see in a single photo:
          lighting, focal point, color, setting, people and so on. Don&rsquo;t combine unrelated rules.
        </li>
        <li>
          <strong>Give each rule its own heading with an ID</strong>, such as <code>### light_01 - Bright, readable scene</code>.
          The ID and title become the criterion&rsquo;s id and name.
        </li>
        <li>
          <strong>Write a <code>Rule:</code> line</strong>: one sentence saying what a good photo does. Phrase it so that
          following the rule is the good outcome (&ldquo;No illustration over the photo&rdquo;, not &ldquo;Illustration over the photo&rdquo;).
        </li>
        <li>
          <strong>Add <code>Weight:</code> high, medium or low</strong>, and <code>Must-pass: yes</code> only for hard
          requirements.
        </li>
        <li>
          <strong>Describe the five scores</strong> on lines starting <code>100:</code>, <code>75:</code>, <code>50:</code>,{" "}
          <code>25:</code> and <code>0:</code>. 100 is what you want, 0 is its opposite, and 50 means both are visible.
          Describe what can be seen, not how the photo was made.
        </li>
        <li>
          <strong>Describe the feel.</strong> A short section with mood words such as bright, natural or genuine gives the
          card its mood words.
        </li>
        <li>
          <strong>Mark everything else as non-scored.</strong> Put logo placement, typography, licensing and similar notes
          under a heading such as <code>## Non-scored notes - no answer-card criteria</code>. They show up under
          &ldquo;Left out&rdquo; instead of becoming criteria.
        </li>
        <li>
          <strong>Don&rsquo;t write rules about who people are</strong> (age, gender, ethnicity, religion, disability, body
          type, wealth). The generator won&rsquo;t turn them into criteria.
        </li>
      </ol>
      <p className="small muted">
        Plain sentences work too, but then the generator guesses: &ldquo;must&rdquo; and &ldquo;never&rdquo; become high weight,
        &ldquo;should&rdquo; and &ldquo;avoid&rdquo; medium, &ldquo;may&rdquo; and &ldquo;welcome&rdquo; low, and it can group rules
        differently each time. Review the card carefully either way.
      </p>
    </details>
  );
}
