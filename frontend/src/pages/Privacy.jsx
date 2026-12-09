import { Link } from 'react-router-dom'

const CONTACT = import.meta.env.VITE_CONTACT_EMAIL || 'weddinglaxmipura2026@gmail.com'

export default function Privacy() {
  return (
    <main className="mx-auto max-w-2xl px-6 py-12 leading-relaxed">
      <p className="text-xs uppercase tracking-[0.3em] text-gold">Wedding Photo Finder</p>
      <h1 className="mt-2 font-serif text-4xl text-plum-700">Privacy Policy</h1>
      <p className="mt-1 text-sm text-ink/50">Last updated: 8 December 2026</p>

      <section className="mt-8 space-y-6 text-ink/80">
        <div>
          <h2 className="font-serif text-2xl text-ink">What this service does</h2>
          <p className="mt-2">
            Wedding Photo Finder helps guests of a wedding find the photos they appear in. The photographer uploads the
            event photos. A guest takes or uploads one selfie, and the service shows the event photos that match the
            guest's face.
          </p>
        </div>

        <div>
          <h2 className="font-serif text-2xl text-ink">Event photos</h2>
          <ul className="mt-2 list-disc space-y-1 pl-6">
            <li>Event photos are stored privately in the organiser's own Google Drive. They are not made public.</li>
            <li>
              For each face in an event photo, the service stores a numeric face signature (512 numbers), the face's
              position in the photo, and the file name. No other personal data is stored.
            </li>
            <li>Photos and face signatures are used only to find guests in this event's photos.</li>
            <li>When the organiser deletes a photo or an event, the photos and their face signatures are deleted.</li>
          </ul>
        </div>

        <div>
          <h2 className="font-serif text-2xl text-ink">Your selfie</h2>
          <ul className="mt-2 list-disc space-y-1 pl-6">
            <li>We search only after you tick the consent box.</li>
            <li>
              Your selfie is processed in memory to create a temporary face signature. It is compared with the event's
              photos and then discarded.
            </li>
            <li>Your selfie and its face signature are never saved: not on disk, not in Google Drive, not in the database.</li>
          </ul>
        </div>

        <div>
          <h2 className="font-serif text-2xl text-ink">Google Drive access</h2>
          <p className="mt-2">
            The service connects to one Google account that is used only for this wedding's photos. It reads, stores and
            shows the event photos in that account's "Wedding Photo Finder" folder, and does not use any other files.
            Google user data is used only to store and show the event photos, and is not shared with anyone else, sold,
            or used for advertising.
          </p>
        </div>

        <div>
          <h2 className="font-serif text-2xl text-ink">Sharing and security</h2>
          <ul className="mt-2 list-disc space-y-1 pl-6">
            <li>We do not sell or share any data with third parties.</li>
            <li>All connections use HTTPS. Photo links are signed and expire after 24 hours.</li>
            <li>The organiser can protect an event with a PIN and can turn guest search off at any time.</li>
          </ul>
        </div>

        <div>
          <h2 className="font-serif text-2xl text-ink">Contact</h2>
          <p className="mt-2">
            Questions, or want a photo of you removed? Email{' '}
            <a className="text-plum-600 underline" href={`mailto:${CONTACT}`}>
              {CONTACT}
            </a>
            .
          </p>
        </div>
      </section>

      <Link to="/" className="btn-ghost mt-10">
        Back to home
      </Link>
    </main>
  )
}
