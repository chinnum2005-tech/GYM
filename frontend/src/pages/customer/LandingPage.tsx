import React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Check,
  Clock,
  Dumbbell,
  MapPin,
  Phone,
  Mail,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react'
import { usePublicPlans, usePublicSettings } from '../../lib/hooks'
import { formatINR } from '../../lib/format'
import { Button, Card } from '../../components/ui'

const GALLERY = [
  {
    src: 'https://images.unsplash.com/photo-1534438327276-14e5300c3a48?auto=format&fit=crop&w=1200&q=80',
    title: 'Strength Floor',
    caption: 'Competition racks & calibrated plates',
  },
  {
    src: 'https://images.unsplash.com/photo-1540497077202-7c8a3999166f?auto=format&fit=crop&w=1200&q=80',
    title: 'Free Weights Zone',
    caption: 'Custom knurled dumbbells up to 60 kg',
  },
  {
    src: 'https://images.unsplash.com/photo-1571902943202-507ec2618e8f?auto=format&fit=crop&w=1200&q=80',
    title: 'Conditioning Deck',
    caption: 'Precision cardio & endurance bays',
  },
]

export const LandingPage: React.FC = () => {
  const { data: gym } = usePublicSettings()
  const { data: plans } = usePublicPlans()
  const navigate = useNavigate()

  const hours = gym?.operating_hours || {
    'Monday - Friday': '05:30 AM – 10:30 PM',
    Saturday: '06:00 AM – 09:30 PM',
    Sunday: '07:00 AM – 06:00 PM',
  }

  return (
    <div>
      {/* Hero */}
      <section className="relative overflow-hidden border-b border-line">
        <div
          className="absolute inset-0 bg-cover bg-center opacity-30"
          style={{
            backgroundImage:
              "url('https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=1800&q=80')",
          }}
        />
        <div className="absolute inset-0 bg-gradient-to-t from-obsidian via-obsidian/80 to-obsidian/40" />

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-24 sm:py-32 lg:py-40">
          <div className="max-w-3xl space-y-6">
            <span className="inline-flex items-center gap-2 rounded-full bg-accent/15 border border-accent/30 px-3.5 py-1.5 text-xs font-semibold text-accent tracking-wide">
              <Sparkles className="h-3.5 w-3.5" /> {gym?.city || 'Performance Fitness Club'}
            </span>
            <h1 className="text-4xl sm:text-6xl lg:text-7xl font-display font-bold leading-[1.03] tracking-tight text-white">
              {gym?.tagline || 'Forge Strength. Own Every Rep.'}
            </h1>
            <p className="text-base sm:text-lg text-muted max-w-2xl leading-relaxed">
              {gym?.about_text ||
                'Join a focused, high-performance training facility. Choose a plan online, pay securely or at the desk, and get your digital membership pass instantly upon confirmation.'}
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link to="/plans">
                <Button size="lg">
                  Explore Plans <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <Link to="/register">
                <Button variant="secondary" size="lg">
                  Create Member Account
                </Button>
              </Link>
            </div>
            <div className="pt-6 flex flex-wrap gap-6 text-xs text-muted">
              <span className="flex items-center gap-2"><Zap className="h-4 w-4 text-accent" /> Live Database Pricing</span>
              <span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-accent" /> Instant Digital QR Pass</span>
              <span className="flex items-center gap-2"><Dumbbell className="h-4 w-4 text-accent" /> Online & Pay-at-Gym Options</span>
            </div>
          </div>
        </div>
      </section>

      {/* About */}
      <section id="about" className="py-20 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-center">
          <div className="space-y-5">
            <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">About Our Gym</p>
            <h2 className="text-3xl sm:text-4xl font-display font-bold text-white leading-tight">
              Built for disciplined training, zero distractions.
            </h2>
            <p className="text-muted leading-relaxed">
              {gym?.about_text ||
                'We bring together elite strength equipment, conditioning space, and attentive coaching under one roof—backed by a seamless digital membership experience.'}
            </p>
            <div className="grid grid-cols-2 gap-4 pt-2">
              {[
                { label: 'Single Dedicated Club', sub: 'Focused member experience' },
                { label: 'Verified Payments', sub: 'Online Razorpay or Desk' },
                { label: 'Digital Receipts', sub: 'Downloadable PDF anytime' },
                { label: 'Smart Renewals', sub: 'Uninterrupted validity' },
              ].map((item) => (
                <div key={item.label} className="p-4 rounded-2xl bg-surface border border-line">
                  <p className="text-sm font-semibold text-white">{item.label}</p>
                  <p className="text-xs text-muted mt-1">{item.sub}</p>
                </div>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-4">
            {GALLERY.slice(0, 2).map((g) => (
              <div key={g.title} className="overflow-hidden rounded-2xl border border-line bg-surface">
                <img src={g.src} alt={g.title} className="h-56 w-full object-cover hover:scale-105 transition-transform duration-500" loading="lazy" />
                <div className="p-3.5">
                  <p className="text-sm font-semibold text-white">{g.title}</p>
                  <p className="text-xs text-muted">{g.caption}</p>
                </div>
              </div>
            ))}
            <div className="col-span-2 overflow-hidden rounded-2xl border border-line bg-surface">
              <img src={GALLERY[2].src} alt={GALLERY[2].title} className="h-48 w-full object-cover hover:scale-105 transition-transform duration-500" loading="lazy" />
            </div>
          </div>
        </div>
      </section>

      {/* Live Plans */}
      <section className="py-20 bg-[#0D0E11] border-y border-line">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-12">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Membership Plans</p>
              <h2 className="text-3xl sm:text-4xl font-display font-bold text-white mt-2">Transparent, live pricing.</h2>
            </div>
            <Link to="/plans" className="text-sm text-accent hover:underline flex items-center gap-1">
              Compare all plans <ArrowRight className="h-4 w-4" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
            {plans?.map((p) => (
              <Card
                key={p.id}
                className={`p-6 flex flex-col justify-between relative ${
                  p.is_featured ? 'border-accent/60 shadow-glow' : ''
                }`}
              >
                {p.is_featured && (
                  <span className="absolute -top-3 left-5 rounded-full bg-accent text-obsidian text-[10px] font-bold uppercase tracking-wider px-3 py-1">
                    Most Popular
                  </span>
                )}
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-xl font-display font-bold text-white">{p.name}</h3>
                    {p.discount_percentage > 0 && (
                      <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                        {p.discount_percentage}% OFF
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-muted mt-1">{p.duration_days} Days Validity</p>

                  <div className="mt-5 flex items-baseline gap-2.5">
                    <span className="text-3xl font-display font-bold text-accent tabular-nums">
                      {formatINR(p.effective_price)}
                    </span>
                    {Number(p.discount_amount) > 0 && (
                      <span className="text-sm text-muted line-through tabular-nums">
                        {formatINR(p.original_price)}
                      </span>
                    )}
                  </div>

                  <p className="text-xs text-muted mt-3 leading-relaxed">{p.description}</p>

                  <ul className="mt-5 space-y-2.5 text-xs text-white/90">
                    {p.facilities?.map((f, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <Check className="h-4 w-4 text-accent shrink-0" />
                        <span>{f}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <Button
                  className="w-full mt-6"
                  variant={p.is_featured ? 'primary' : 'secondary'}
                  onClick={() => navigate(`/submit-request?planId=${p.id}`)}
                >
                  Request {p.name}
                </Button>
              </Card>
            ))}
          </div>
        </div>
      </section>

      {/* Facilities */}
      <section id="facilities" className="py-20 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl mb-10">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Facilities & Amenities</p>
          <h2 className="text-3xl sm:text-4xl font-display font-bold text-white mt-2">Everything you need under one roof.</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {(gym?.facilities || []).map((fac, idx) => (
            <div key={idx} className="p-5 rounded-2xl bg-surface border border-line hover:border-accent/40 transition-colors flex items-center gap-3">
              <div className="h-9 w-9 rounded-xl bg-accent/10 border border-accent/25 flex items-center justify-center text-accent shrink-0">
                <Dumbbell className="h-4 w-4" />
              </div>
              <span className="text-sm font-medium text-white">{fac}</span>
            </div>
          ))}
        </div>
      </section>

      {/* Location & Hours */}
      <section id="location" className="py-20 bg-[#0D0E11] border-t border-line">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-2 gap-10">
          <div className="space-y-6">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Visit Us</p>
              <h2 className="text-3xl font-display font-bold text-white mt-2">Location, Hours & Contact</h2>
            </div>

            <div className="space-y-4 text-sm">
              <div className="flex items-start gap-3">
                <MapPin className="h-5 w-5 text-accent shrink-0 mt-0.5" />
                <div>
                  <p className="text-white font-semibold">Address</p>
                  <p className="text-muted">{gym?.address}, {gym?.city}</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <Phone className="h-5 w-5 text-accent shrink-0 mt-0.5" />
                <div>
                  <p className="text-white font-semibold">Phone</p>
                  <p className="text-muted">{gym?.phone}</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <Mail className="h-5 w-5 text-accent shrink-0 mt-0.5" />
                <div>
                  <p className="text-white font-semibold">Email</p>
                  <p className="text-muted">{gym?.email}</p>
                </div>
              </div>
            </div>

            <Card className="p-5">
              <div className="flex items-center gap-2 text-sm font-semibold text-white mb-3">
                <Clock className="h-4 w-4 text-accent" /> Operating Hours
              </div>
              <div className="space-y-2 text-sm">
                {Object.entries(hours).map(([day, time]) => (
                  <div key={day} className="flex justify-between gap-4 border-b border-line/50 pb-2 last:border-0 last:pb-0">
                    <span className="text-muted">{day}</span>
                    <span className="text-white font-medium">{time}</span>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <div className="rounded-2xl overflow-hidden border border-line bg-surface min-h-[340px] flex flex-col">
            {gym?.google_maps_embed_url ? (
              <iframe
                src={gym.google_maps_embed_url}
                title="Gym Location Map"
                className="w-full h-full min-h-[340px] border-0"
                loading="lazy"
                referrerPolicy="no-referrer-when-downgrade"
              />
            ) : (
              <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
                <MapPin className="h-10 w-10 text-accent mb-3" />
                <p className="text-base font-display font-semibold text-white">{gym?.gym_name}</p>
                <p className="text-sm text-muted mt-1">{gym?.address}, {gym?.city}</p>
                <a
                  href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${gym?.gym_name || ''} ${gym?.address || ''} ${gym?.city || ''}`)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-5"
                >
                  <Button variant="outline" size="sm">Open in Google Maps</Button>
                </a>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  )
}
