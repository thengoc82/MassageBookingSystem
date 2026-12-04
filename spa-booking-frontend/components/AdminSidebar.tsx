'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { BedDouble, CalendarDays, Columns3, Store, UsersRound, Tags, Clock, UserRound, Ticket, ArrowLeftRight, Landmark } from 'lucide-react';
import SidebarNav from './SidebarNav';

const links = [
  { href: '/admin', label: 'Schedule', icon: CalendarDays },
  { href: '/admin/bookings', label: 'Bookings', icon: Columns3 },
  { href: '/admin/shops', label: 'Shops', icon: Store },
  { href: '/admin/therapists', label: 'Therapists', icon: UsersRound },
  { href: '/admin/beds', label: 'Beds', icon: BedDouble },
  { href: '/admin/courses', label: 'Courses', icon: Tags },
  { href: '/admin/schedules', label: 'Therapist schedules', icon: Clock },
  { href: '/admin/transfers', label: 'Staff transfers', icon: ArrowLeftRight },
  { href: '/admin/packages', label: 'Packages', icon: Ticket },
  { href: '/admin/bank-transactions', label: 'Bank transfers', icon: Landmark },
  { href: '/admin/profiles', label: 'Linked phones', icon: UsersRound },
  { href: '/admin/customers', label: 'Customers', icon: UserRound },
];

export default function AdminSidebar() {
  const { t } = useLocale();
  return <SidebarNav links={links.map(link => ({ ...link, label: t(link.label) }))} label={t("Admin")} />;
}
