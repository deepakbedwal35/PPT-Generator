import { Link } from 'react-router';
import { ContactLine, LegalPage, List, operatorName, Section } from '../components/LegalPage.jsx';
import { textLink } from '../components/ui.js';
import { site } from '../site.js';

export default function TermsPage() {
  return (
    <LegalPage title="Terms and conditions">
      <p>
        These terms apply to your use of {site.name}, which is run by {operatorName}. By using the site you agree
        to them. If you do not agree, do not use the site.
      </p>

      <Section title="What the service does">
        <p>
          {site.name} turns a topic, or a PDF or text you provide, into a LaTeX Beamer presentation using a large language
          model, compiles it to PDF and converts it to PowerPoint. It can also convert an existing PDF to
          PowerPoint. Features, limits and availability may change at any time, and the service may be paused or
          stopped without notice.
        </p>
      </Section>

      <Section title="Generated content">
        <List>
          <li>
            Slides are written by an AI model and can contain mistakes, outdated information or statements that are
            not supported by your PDF. Check every slide before you present, publish or submit it.
          </li>
          <li>
            Generated content is not professional, medical, legal or financial advice.
          </li>
          <li>
            You are responsible for how you use the slides, including following the rules of your school,
            employer or publisher on AI-generated work.
          </li>
        </List>
      </Section>

      <Section title="Your content">
        <List>
          <li>
            You keep all rights to the text and files you provide. {operatorName.charAt(0).toUpperCase() + operatorName.slice(1)} claims
            no ownership of them or of the slides generated for you.
          </li>
          <li>
            Only upload material you have the right to use, and do not upload confidential or personal information
            you are not allowed to share with the third parties listed in the{' '}
            <Link to="/privacy" className={textLink}>privacy policy</Link>.
          </li>
        </List>
      </Section>

      <Section title="Images">
        <p>
          Images added from Wikimedia Commons remain under their own licenses. Many require you to credit the author
          or share adaptations under the same license. {site.name} does not add these credits for you, so check the
          license of each image on Wikimedia Commons before you share or publish the deck.
        </p>
      </Section>

      <Section title="Acceptable use">
        <p>Do not use {site.name} to:</p>
        <List>
          <li>create unlawful, defamatory or infringing material, or material that harasses others;</li>
          <li>send automated or bulk requests, or try to disrupt, overload or get around the limits of the service;</li>
          <li>upload files that contain malware or are designed to attack the server.</li>
        </List>
        <p>Access may be blocked for anyone who breaks these rules.</p>
      </Section>

      <Section title="Third-party services">
        <p>
          The service relies on Google's Gemini API, Wikimedia Commons and, if you choose, Overleaf. Their own terms
          and policies apply to your content when it reaches them.
        </p>
      </Section>

      <Section title="No warranty and limitation of liability">
        <p>
          The service is provided as is, without any warranty that it will be accurate, available or fit for a
          particular purpose. To the extent the law allows, {operatorName} is not liable for any loss or damage
          arising from your use of the service or of the slides it produces. Nothing in these terms limits rights
          you have under laws that cannot be excluded.
        </p>
      </Section>

      <Section title="Changes to these terms">
        <p>
          These terms may be updated. The new version will be posted on this page with a new date at the top, and
          continuing to use the site after that means you accept it.
        </p>
      </Section>

      <Section title="Contact">
        <ContactLine />
      </Section>
    </LegalPage>
  );
}
