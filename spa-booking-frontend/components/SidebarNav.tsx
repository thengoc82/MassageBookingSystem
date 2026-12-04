'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { LucideIcon } from 'lucide-react';

export interface SidebarLink {
  href: string;
  label: string;
  icon: LucideIcon;
}

export default function SidebarNav({ links, label }: { links: SidebarLink[]; label: string }) {
  const pathname = usePathname();

  return (
    <aside className="w-14 shrink-0 bg-espresso px-2 py-5 text-white min-h-[calc(100vh-57px)] md:w-60 md:px-3">
      <nav aria-label={label} className="flex flex-col gap-0.5">
        {links.map(({ href, label: text, icon: Icon }) => {
          const active = pathname === href;
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? 'page' : undefined}
              title={text}
              className={`flex items-center justify-center gap-3 rounded-lg px-2 py-2.5 md:justify-start md:px-3 text-sm font-medium transition-colors ${
                active ? 'bg-espresso-2 text-white' : 'text-white/70 hover:bg-espresso-2 hover:text-white'
              }`}
            >
              <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
              <span className="sr-only md:not-sr-only">{text}</span>
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
