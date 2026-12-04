import { ContactLine, LegalPage, List, operatorName, Section } from '../components/LegalPage.jsx';
import { textLink } from '../components/ui.js';
import { site } from '../site.js';

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy policy">
      <p>
        This policy explains what happens to the information you give {site.name}, which is run by {operatorName}.
        {site.name} has no accounts, sets no cookies and loads no analytics, advertising or third-party scripts.
        Your current deck is saved in your own browser (see below), not on our server.
      </p>

      <Section title="What you send">
        <List>
          <li>The topic or brief you type and your picture setting.</li>
          <li>A reference PDF or pasted source text, if you provide one.</li>
          <li>
            Title slide details, such as names, roll numbers, course, guide and institution, if you enter them.
          </li>
          <li>Slide content and LaTeX that you edit, when you update or build slides.</li>
          <li>PDF files that you convert on the Import PDF page.</li>
        </List>
      </Section>

      <Section title="Who receives it">
        <List>
          <li>
            <strong>Google (Gemini API).</strong> Your brief is sent to Google to plan and write the slides. If you
            provide a reference PDF or pasted text, that text is also sent, both to find the passages that match
            your topic and to write the slides. Title slide details are never sent to Google: they are only placed
            on the title slide. Google handles this content under its{' '}
            <a href="https://ai.google.dev/gemini-api/terms" className={textLink} rel="noreferrer">Gemini API terms</a>.
            Depending on how the API account behind this site is set up, those terms may allow Google to keep the
            content and use it to improve its products. Do not include information you are not allowed to share
            with Google.
          </li>
          <li>
            <strong>Wikimedia Commons.</strong> When images are turned on, search terms taken from the slide titles
            and topic are sent to Wikimedia Commons, and matching images are downloaded from it.
          </li>
          <li>
            <strong>Remote LaTeX compiler.</strong> If this server has no LaTeX compiler of its own and is set up to
            use a remote compilation service, your Beamer source is sent to that service to produce the PDF.
          </li>
          <li>
            <strong>Overleaf.</strong> Only if you click Open in Overleaf, your browser sends the Beamer source and its pictures
            directly to Overleaf, and{' '}
            <a href="https://www.overleaf.com/legal" className={textLink} rel="noreferrer">Overleaf's policies</a> apply.
          </li>
        </List>
        <p>Your information is not sold, and it is not shared with anyone else.</p>
      </Section>

      <Section title="How long it is kept">
        <List>
          <li>
            Files created while compiling and converting slides are written to temporary folders on the server and
            deleted as soon as each request finishes.
          </li>
          <li>
            To avoid processing the same material twice, the server keeps the last four reference PDFs or pasted
            texts, with their extracted text and search index, in memory. They are removed when newer PDFs replace them or when
            the server restarts. They are never written to disk.
          </li>
          <li>
            Your current deck (slide content, pictures, previews and the built PDF and PowerPoint files) and the
            New deck form are saved in your browser&apos;s storage on this device, so a page refresh does not lose
            them. They are never sent anywhere by this. Start over on the Edit page, or clearing your browser&apos;s
            site data, deletes them.
          </li>
          <li>
            The server prints a log line for each request, containing your IP address, the time and the address
            requested. It does not log the content you send. The company hosting this site may keep its own access
            logs.
          </li>
        </List>
      </Section>

      <Section title="Your choices">
        <p>
          You can use {site.name} without source material and without pictures, in which case only your brief is
          sent to Google. Editing slides, changing themes and converting PDFs do not use the Gemini API at all.
        </p>
      </Section>

      <Section title="Children">
        <p>{site.name} is not directed at children under 13, and it does not knowingly collect their information.</p>
      </Section>

      <Section title="Changes to this policy">
        <p>
          If this policy changes, the new version will be posted on this page with a new date at the top.
        </p>
      </Section>

      <Section title="Contact">
        <p>Questions or requests about your information can be sent to:</p>
        <ContactLine />
      </Section>
    </LegalPage>
  );
}
