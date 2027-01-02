import React, { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Check,
  Clock,
  Dumbbell,
  Mail,
  MapPin,
  Phone,
  QrCode,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react'
import { usePublicPlans, usePublicSettings } from '../../lib/hooks'
import { formatINR } from '../../lib/format'
import { formatDurationLabel, groupPlansByCategory } from '../../lib/planCategories'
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

const HOW_IT_WORKS = [
  { step: '01', title: 'Select a Plan', desc: 'Explore live pricing and submit your membership payment request in seconds.' },
  { step: '02', title: 'Pay via UPI QR', desc: 'Receive the official owner UPI QR code directly inside your member portal.' },
  { step: '03', title: 'Upload Proof', desc: 'Attach your screenshot or UTR reference for fast, direct owner verification.' },
  { step: '04', title: 'Start Training', desc: 'Unlock your digital QR membership pass and full dashboard once approved.' },
]

export const LandingPage: React.FC = () => {
  const { data: gym } = usePublicSettings()
  const { data: plans } = usePublicPlans()
  const navigate = useNavigate()
  const [selectedCategory, setSelectedCategory] = useState<string>('STRENGTH')

  const planGroups = useMemo(() => groupPlansByCategory(plans || []), [plans])
  const activeGroup =
    planGroups.find((g) => g.key === selectedCategory) || planGroups[0] || null

  const hours = gym?.operating_hours || {
    'Monday - Friday': '05:30 AM – 10:30 PM',
    Saturday: '06:00 AM – 09:30 PM',
    Sunday: '07:00 AM – 06:00 PM',
  }

  return (
    <div className="space-y-4">
      {/* Premium Hero Section */}
      <section className="relative overflow-hidden border-b border-line/70">
        <div
          className="absolute inset-0 bg-cover bg-center opacity-20 dark:opacity-30 transition-opacity duration-300"
          style={{
            backgroundImage:
              "url('https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=1800&q=80')",
          }}
        />
        <div
          className="absolute inset-0"
          style={{
            background:
              'linear-gradient(180deg, rgb(var(--bg-base-rgb) / 0.45) 0%, rgb(var(--bg-base-rgb) / 0.85) 70%, rgb(var(--bg-base-rgb)) 100%)',
          }}
        />

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 sm:py-28 lg:py-36">
          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-12">
            <div className="max-w-3xl space-y-6 animate-fade-up">
            <span className="inline-flex items-center gap-2 rounded-full btn-soft-themed px-4 py-1.5 text-xs font-semibold tracking-wide">
              <Sparkles className="h-3.5 w-3.5" /> {gym?.gym_name || 'MD Fitness'} • {gym?.city || 'Performance Club'}
            </span>

            <h1 className="text-4xl sm:text-6xl lg:text-[68px] font-display font-extrabold leading-[1.04] tracking-tight text-fg">
              Elevate your <span className="accent-gradient-text">strength</span> &amp; everyday vitality.
            </h1>

            <p className="text-base sm:text-lg text-muted max-w-2xl leading-relaxed">
              {gym?.about_text ||
                'A thoughtfully designed fitness studio with modern strength hardware, cardio bays, and effortless owner-verified UPI QR membership management.'}
            </p>

            <div className="flex flex-wrap gap-3 pt-2">
              <Link to="/plans">
                <Button size="lg" variant="primary">
                  Explore Plans <ArrowRight className="h-4 w-4" />
                </Button>
              </Link>
              <Link to="/register">
                <Button variant="secondary" size="lg">
                  Create Member Account
                </Button>
              </Link>
            </div>

            <div className="pt-8 grid grid-cols-1 sm:grid-cols-3 gap-3 max-w-2xl">
              {[
                { icon: Zap, label: 'Live Database Pricing', sub: 'Always transparent' },
                { icon: QrCode, label: 'Direct UPI QR Flow', sub: 'Zero gateway fees' },
                { icon: ShieldCheck, label: 'Digital Member Pass', sub: 'Verified QR check-in' },
              ].map((t) => (
                <div
                  key={t.label}
                  className="flex items-center gap-3 rounded-2xl surface-card border border-line/80 px-3.5 py-3"
                >
                  <span className="h-9 w-9 rounded-xl btn-soft-themed flex items-center justify-center shrink-0">
                    <t.icon className="h-4 w-4" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-fg truncate">{t.label}</p>
                    <p className="text-[11px] text-muted truncate">{t.sub}</p>
                  </div>
                </div>
              ))}
            </div>
            </div>

            <div className="hidden lg:flex shrink-0 items-center justify-center animate-fade-up">
              <img
                src={gym?.logo_url || '/logo.png'}
                alt={`${gym?.gym_name || 'MD Fitness'} logo`}
                className="h-80 w-80 xl:h-96 xl:w-96 rounded-full object-cover shadow-2xl drop-shadow-[0_0_45px_rgba(245,158,11,0.28)]"
              />
            </div>
          </div>
        </div>
      </section>

      {/* About & Gallery */}
      <section id="about" className="py-20 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-center">
          <div className="space-y-6 animate-fade-up">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">About {gym?.gym_name || 'MD Fitness'}</p>
              <h2 className="text-3xl sm:text-4xl font-display font-extrabold text-fg leading-tight mt-2">
                Minimalist design. Serious training environment.
              </h2>
            </div>
            <p className="text-muted leading-relaxed">
              {gym?.about_text ||
                'Everything inside our club is curated for focus—clean layouts, well-maintained competition equipment, and attentive personal guidance.'}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1">
              {[
                { label: 'Single Dedicated Club', sub: 'Focused community atmosphere' },
                { label: 'Direct UPI QR', sub: 'Owner-verified activation' },
                { label: 'Digital Receipts', sub: 'Downloadable PDF anytime' },
                { label: 'Smart Renewals', sub: 'Seamless validity tracking' },
              ].map((item) => (
                <Card key={item.label} hoverable className="p-4">
                  <p className="text-sm font-bold text-fg">{item.label}</p>
                  <p className="text-xs text-muted mt-1">{item.sub}</p>
                </Card>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4">
            {GALLERY.slice(0, 2).map((g) => (
              <div key={g.title} className="group overflow-hidden rounded-3xl surface-card border border-line">
                <div className="overflow-hidden h-52 sm:h-56">
                  <img
                    src={g.src}
                    alt={g.title}
                    className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                    loading="lazy"
                  />
                </div>
                <div className="p-4">
                  <p className="text-sm font-bold text-fg">{g.title}</p>
                  <p className="text-xs text-muted mt-0.5">{g.caption}</p>
                </div>
              </div>
            ))}
            <div className="col-span-2 group overflow-hidden rounded-3xl surface-card border border-line">
              <div className="overflow-hidden h-48">
                <img
                  src={GALLERY[2].src}
                  alt={GALLERY[2].title}
                  className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                  loading="lazy"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section className="py-16 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto mb-10">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Simple Onboarding</p>
          <h2 className="text-3xl font-display font-extrabold text-fg mt-2">Join in 4 effortless steps</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {HOW_IT_WORKS.map((item) => (
            <Card key={item.step} hoverable className="p-6 space-y-3">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl btn-soft-themed font-mono text-xs font-bold">
                {item.step}
              </span>
              <h3 className="text-base font-display font-bold text-fg">{item.title}</h3>
              <p className="text-xs text-muted leading-relaxed">{item.desc}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* Membership Plans */}
      <section className="py-20 border-y border-line/70 bg-surface/40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Membership Plans</p>
              <h2 className="text-3xl sm:text-4xl font-display font-extrabold text-fg mt-2">
                Transparent, live pricing.
              </h2>
              <p className="text-xs sm:text-sm text-muted mt-1">
                Regular memberships carry a one-time ₹500 admission fee. Personal Training packages require no admission fee.
              </p>
            </div>
            <Link to="/plans">
              <Button variant="soft" size="sm">
                View all 12 plans <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>

          {planGroups.length > 0 && (
            <div className="flex flex-wrap gap-2 mb-8">
              {planGroups.map((g) => (
                <button
                  key={g.key}
                  type="button"
                  onClick={() => setSelectedCategory(g.key)}
                  className={`px-4 py-2 rounded-full text-xs font-semibold transition-all border ${
                    activeGroup?.key === g.key
                      ? 'btn-primary-themed border-transparent shadow-soft'
                      : 'bg-surface border-line text-muted hover:text-fg hover:border-accent/40'
                  }`}
                >
                  {g.label}
                </button>
              ))}
            </div>
          )}

          {activeGroup && (
            <div
              className={`grid grid-cols-1 md:grid-cols-2 gap-6 ${
                activeGroup.plans.length >= 4 ? 'xl:grid-cols-4' : 'xl:grid-cols-2 max-w-4xl'
              }`}
            >
              {activeGroup.plans.map((p) => {
                const hasAdmission = Number(p.admission_fee) > 0
                return (
                  <Card
                    key={p.id}
                    hoverable
                    className={`p-6 flex flex-col justify-between relative ${
                      p.is_featured ? 'border-accent/60 ring-1 ring-accent/25' : ''
                    }`}
                  >
                    {p.is_featured && (
                      <span className="absolute -top-3 left-5 rounded-full btn-primary-themed text-[10px] font-bold uppercase tracking-wider px-3.5 py-1">
                        Recommended
                      </span>
                    )}
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-lg font-display font-extrabold text-fg leading-snug">{p.name}</h3>
                        {p.discount_percentage > 0 && (
                          <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 whitespace-nowrap">
                            {p.discount_percentage}% OFF
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-muted mt-1">{formatDurationLabel(p.duration_days)}</p>

                      <div className="mt-5 flex items-baseline gap-2.5">
                        <span className="text-3xl font-display font-extrabold text-accent tabular-nums">
                          {formatINR(p.effective_price)}
                        </span>
                        {Number(p.discount_amount) > 0 && (
                          <span className="text-sm text-muted line-through tabular-nums">
                            {formatINR(p.original_price)}
                          </span>
                        )}
                      </div>

                      {hasAdmission ? (
                        <p className="text-[11px] text-muted mt-1.5 tabular-nums">
                          + {formatINR(p.admission_fee)} admission fee • Total{' '}
                          <span className="font-semibold text-fg">{formatINR(p.total_with_admission)}</span>
                        </p>
                      ) : (
                        <p className="text-[11px] text-emerald-400 font-semibold mt-1.5">
                          No admission fee
                        </p>
                      )}

                      <p className="text-xs text-muted mt-3 leading-relaxed">{p.description}</p>

                      <ul className="mt-4 space-y-2 text-xs text-fg/90">
                        {p.facilities?.map((f, i) => (
                          <li key={i} className="flex items-start gap-2.5">
                            <span className="h-4 w-4 rounded-full bg-accent/15 text-accent flex items-center justify-center shrink-0 mt-0.5">
                              <Check className="h-3 w-3" />
                            </span>
                            <span>{f}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <Button
                      className="w-full mt-6"
                      variant={p.is_featured ? 'primary' : 'soft'}
                      onClick={() => navigate(`/submit-request?planId=${p.id}`)}
                    >
                      Request Plan
                      <ArrowRight className="h-4 w-4" />
                    </Button>
                  </Card>
                )
              })}
            </div>
          )}
        </div>
      </section>

      {/* Facilities */}
      <section id="facilities" className="py-20 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl mb-10">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Facilities &amp; Amenities</p>
          <h2 className="text-3xl sm:text-4xl font-display font-extrabold text-fg mt-2">
            Everything you need under one roof.
          </h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {(gym?.facilities || []).map((fac, idx) => (
            <Card key={idx} hoverable className="p-5 flex items-center gap-3.5">
              <div className="h-10 w-10 rounded-xl btn-soft-themed flex items-center justify-center shrink-0">
                <Dumbbell className="h-4 w-4" />
              </div>
              <span className="text-sm font-semibold text-fg">{fac}</span>
            </Card>
          ))}
        </div>
      </section>

      {/* Location & Hours */}
      <section id="location" className="py-20 border-t border-line/70">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-2 gap-10">
          <div className="space-y-6">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-accent">Visit Us</p>
              <h2 className="text-3xl font-display font-extrabold text-fg mt-2">Location, Hours &amp; Contact</h2>
            </div>

            <div className="space-y-4 text-sm">
              {[
                { icon: MapPin, title: 'Address', value: `${gym?.address || ''}${gym?.city ? `, ${gym.city}` : ''}` },
                { icon: Phone, title: 'Phone', value: gym?.phone || '' },
                { icon: Mail, title: 'Email', value: gym?.email || '' },
              ].map((info) => (
                <div key={info.title} className="flex items-start gap-3.5">
                  <span className="h-9 w-9 rounded-xl btn-soft-themed flex items-center justify-center shrink-0">
                    <info.icon className="h-4 w-4" />
                  </span>
                  <div>
                    <p className="text-fg font-bold">{info.title}</p>
                    <p className="text-muted">{info.value}</p>
                  </div>
                </div>
              ))}
            </div>

            <Card className="p-5">
              <div className="flex items-center gap-2 text-sm font-bold text-fg mb-3">
                <Clock className="h-4 w-4 text-accent" /> Operating Hours
              </div>
              <div className="space-y-2.5 text-sm">
                {Object.entries(hours).map(([day, time]) => (
                  <div key={day} className="flex justify-between gap-4 border-b border-line/60 pb-2 last:border-0 last:pb-0">
                    <span className="text-muted">{day}</span>
                    <span className="text-fg font-semibold">{time}</span>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <Card className="overflow-hidden min-h-[360px] flex flex-col">
            {gym?.google_maps_embed_url ? (
              <iframe
                src={gym.google_maps_embed_url}
                title="MD Fitness Location Map"
                className="w-full h-full min-h-[360px] border-0"
                loading="lazy"
                referrerPolicy="no-referrer-when-downgrade"
              />
            ) : (
              <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
                <span className="h-14 w-14 rounded-2xl btn-soft-themed flex items-center justify-center mb-4">
                  <MapPin className="h-7 w-7" />
                </span>
                <p className="text-lg font-display font-bold text-fg">{gym?.gym_name || 'MD Fitness'}</p>
                <p className="text-sm text-muted mt-1 max-w-sm">
                  {gym?.address}{gym?.city ? `, ${gym.city}` : ''}
                </p>
                <a
                  href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${gym?.gym_name || ''} ${gym?.address || ''} ${gym?.city || ''}`)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-6"
                >
                  <Button variant="soft" size="md">
                    Open in Google Maps <ArrowRight className="h-4 w-4" />
                  </Button>
                </a>
              </div>
            )}
          </Card>
        </div>
      </section>
    </div>
  )
}
