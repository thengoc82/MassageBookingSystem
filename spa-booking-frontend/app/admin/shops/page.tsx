'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import type { Shop } from '@/types';

const inputClass = 'rounded-lg border border-line bg-ivory px-3 py-2 text-sm text-espresso';
const emptyForm = { shopName: '', address: '', phoneNumber: '', openTime: '08:00', closeTime: '21:00', imageUrl: '', description: '' };

function Thumbnail({ url, name }: { url?: string | null; name: string }) {
  if (!url) {
    return <span aria-hidden="true" className="flex h-20 w-28 shrink-0 items-center justify-center rounded-lg bg-bronze-soft text-2xl font-semibold text-bronze-deep">{name.slice(0, 1).toUpperCase()}</span>;
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt="" className="h-20 w-28 shrink-0 rounded-lg object-cover" />;
}

function AdminShops() {
  const { t } = useLocale();
  const [shops, setShops] = useState<Shop[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [edit, setEdit] = useState({ imageUrl: '', description: '' });

  const load = async () => {
    try {
      const res = await api.admin.getShops();
      setShops(res.data?.data || res.data || []);
    } catch { setError('Could not load shops.'); } finally { setLoading(false); }
  };

  useEffect(() => { void load(); }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      await api.admin.createShop({ ...form, imageUrl: form.imageUrl || undefined, description: form.description || undefined });
      setForm(emptyForm);
      await load();
    } catch (err: unknown) { setError(err instanceof Error ? err.message : 'Could not create the shop.'); }
  };

  const saveDisplay = async (shop: Shop) => {
    setSaving(true);
    setError('');
    try {
      await api.admin.updateShop(shop.shopId, { imageUrl: edit.imageUrl.trim() || null, description: edit.description.trim() || null });
      setEditingId(null);
      await load();
    } catch (err: unknown) { setError(err instanceof Error ? err.message : 'Could not save the shop.'); }
    finally { setSaving(false); }
  };

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 p-8">
        <h1 className="mb-6 text-3xl font-bold text-espresso">{t("Shops")}</h1>

        <form onSubmit={handleCreate} className="mb-6 grid gap-4 rounded-xl border border-line bg-ivory p-6 md:grid-cols-2">
          <input placeholder={t("Shop Name")} value={form.shopName} onChange={e => setForm({ ...form, shopName: e.target.value })} className={inputClass} required />
          <input placeholder={t("Address")} value={form.address} onChange={e => setForm({ ...form, address: e.target.value })} className={inputClass} required />
          <input placeholder={t("Phone Number")} value={form.phoneNumber} onChange={e => setForm({ ...form, phoneNumber: e.target.value })} className={inputClass} required />
          <div className="flex gap-2">
            <input type="time" aria-label={t("Opening time")} value={form.openTime} onChange={e => setForm({ ...form, openTime: e.target.value })} className={`${inputClass} flex-1`} />
            <input type="time" aria-label={t("Closing time")} value={form.closeTime} onChange={e => setForm({ ...form, closeTime: e.target.value })} className={`${inputClass} flex-1`} />
          </div>
          <input placeholder={t("Image URL (e.g. /images/branch-shinjuku.jpg)")} value={form.imageUrl} onChange={e => setForm({ ...form, imageUrl: e.target.value })} className={inputClass} />
          <input placeholder={t("Short description")} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} className={inputClass} />
          <button type="submit" className="rounded-lg bg-bronze py-2.5 text-white hover:bg-bronze-deep md:col-span-2">{t("Create Shop")}</button>
        </form>

        {error && <p role="alert" className="mb-4 rounded-lg border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</p>}

        {loading ? <div className="text-ink-soft">{t("Loading...")}</div> : (
          <div className="space-y-3">
            {shops.map(shop => (
              <div key={shop.shopId} className="rounded-lg border border-line bg-ivory p-4">
                <div className="flex gap-4">
                  <Thumbnail url={shop.imageUrl} name={shop.shopName} />
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-espresso">{shop.shopName}</div>
                    <div className="text-sm text-ink-soft">{shop.address} · {shop.phoneNumber}</div>
                    <div className="mt-1 text-xs text-ink-soft">{t(shop.status)} · {shop.openTime}–{shop.closeTime}</div>
                    {shop.description && <p className="mt-2 text-sm text-espresso">{shop.description}</p>}
                  </div>
                  {editingId !== shop.shopId && (
                    <button
                      type="button"
                      onClick={() => { setEditingId(shop.shopId); setEdit({ imageUrl: shop.imageUrl || '', description: shop.description || '' }); }}
                      className="h-fit rounded-lg border border-line px-3 py-1.5 text-sm text-espresso hover:bg-bronze-soft"
                    >
                      {t("Edit display")}
                    </button>
                  )}
                </div>
                {editingId === shop.shopId && (
                  <form
                    className="mt-4 grid gap-3 border-t border-line pt-4 md:grid-cols-2"
                    onSubmit={event => { event.preventDefault(); void saveDisplay(shop); }}
                  >
                    <label className="text-sm text-espresso">{t("Image URL")}
                      <input value={edit.imageUrl} onChange={e => setEdit({ ...edit, imageUrl: e.target.value })} className={`${inputClass} mt-1 block w-full`} placeholder="/images/branch-shinjuku.jpg" />
                    </label>
                    <div className="flex items-end">
                      <Thumbnail url={edit.imageUrl.trim() || null} name={shop.shopName} />
                    </div>
                    <label className="text-sm text-espresso md:col-span-2">{t("Description")}
                      <textarea value={edit.description} onChange={e => setEdit({ ...edit, description: e.target.value })} rows={3} className={`${inputClass} mt-1 block w-full`} />
                    </label>
                    <div className="flex gap-2 md:col-span-2">
                      <button type="submit" disabled={saving} className="rounded-lg bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{t("Save")}</button>
                      <button type="button" onClick={() => setEditingId(null)} className="rounded-lg border border-line px-4 py-2 text-sm text-espresso">{t("Cancel")}</button>
                    </div>
                  </form>
                )}
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['admin']}>
      <AdminShops />
    </RequireAuth>
  );
}
