import {
  Accessibility, Activity, Baby, Bandage, Bone, Brain, Cross,
  Droplet, Droplets, Dumbbell, Ear, Eye, FlaskConical, Hand,
  Heart, MoonStar, Pill, Salad, ScanLine, Siren, Smile, Sparkles,
  Stethoscope, Syringe, Venus, Waves, Wind, Dna,
} from 'lucide-react'
import { specialtyVisual } from '../lib/specialtyVisual'

const ICONS = {
  heart: Heart,
  wind: Wind,
  bone: Bone,
  brain: Brain,
  eye: Eye,
  ear: Ear,
  baby: Baby,
  venus: Venus,
  sparkles: Sparkles,
  smile: Smile,
  droplets: Droplets,
  droplet: Droplet,
  activity: Activity,
  waves: Waves,
  'moon-star': MoonStar,
  dna: Dna,
  syringe: Syringe,
  salad: Salad,
  dumbbell: Dumbbell,
  'scan-line': ScanLine,
  flask: FlaskConical,
  pill: Pill,
  siren: Siren,
  bandage: Bandage,
  hand: Hand,
  accessibility: Accessibility,
  stethoscope: Stethoscope,
  cross: Cross,
}

/**
 * أيقونة تخصص بشكلها ولونها (متغيرات CSS) — قلب غير صدرية غير
 * باطنة غير عظام، في «التخصصات المتاحة» وبطاقات التخصص بالرئيسية.
 * tile: تعرض الأيقونة داخل مربع ملوّن كالشكل القديم لبطاقات التخصص.
 */
export default function SpecialtyIcon({ name, className = 'h-4 w-4', tile = false, tileClassName = '' }) {
  const visual = specialtyVisual(name)
  const Icon = ICONS[visual.icon] || Cross
  if (!tile) {
    return <Icon className={className} style={{ color: visual.color }} aria-hidden="true" />
  }
  return (
    <span
      className={`flex items-center justify-center rounded-2xl ${tileClassName}`}
      style={{ background: visual.surface, color: visual.color }}
      aria-hidden="true"
    >
      <Icon className={className} />
    </span>
  )
}
