'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { CalendarDays, Clock, Columns3, UserRound } from 'lucide-react';
import SidebarNav from './SidebarNav';

const links = [
  { href: '/therapist', label: 'Today', icon: CalendarDays },
  { href: '/therapist/schedule', label: 'Schedule', icon: Clock },
  { href: '/therapist/bookings', label: 'My bookings', icon: Columns3 },
  { href: '/therapist/profile', label: 'Profile', icon: UserRound },
];

export default function TherapistSidebar() {
  const { t } = useLocale();
  return <SidebarNav links={links.map(link => ({ ...link, label: t(link.label) }))} label={t("Therapist")} />;
}
