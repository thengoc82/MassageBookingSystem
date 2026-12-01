'use client';
import { useLocale } from "@/contexts/LocaleContext";

const ITEMS = [
  { label: 'Available', swatch: 'bg-free-soft border-free/40' },
  { label: 'Booked', swatch: 'bg-booked border-booked-deep' },
  { label: 'Not enough time for this session', swatch: 'bg-booked-soft border-booked/30' },
  { label: 'No beds left', swatch: 'bg-nobed-soft hatch-nobed border-nobed/50' },
  { label: 'Off shift or past', swatch: 'bg-off hatch-off border-line' },
];

export default function ScheduleLegend() {
  const { t } = useLocale();
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
      {ITEMS.map(item => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={`h-3.5 w-3.5 rounded-sm border ${item.swatch}`} />
          {t(item.label)}
        </li>
      ))}
    </ul>
  );
}
