"use client";

import { useLocale } from "@/contexts/LocaleContext";

export function SiteBrand() {
  const { t } = useLocale();
  return <>{t("Massage Booking App")}</>;
}

export function SiteFooter() {
  const { t } = useLocale();
  return <p>&copy; 2026 {t("Massage Booking App")}. {t("All rights reserved.")}</p>;
}
