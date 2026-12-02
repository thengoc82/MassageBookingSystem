'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';

function AdminCourses() {
  const { t } = useLocale();
  const [shops, setShops] = useState<any[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [courses, setCourses] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState({
    courseName: '',
    courseType: 'main' as 'main' | 'addon',
    durations: [{ duration: 15, price: 0 }] as { duration: number; price: number }[],
  });

  useEffect(() => {
    api.admin.getShops().then(res => {
      const list = res.data?.data || res.data || [];
      setShops(list);
      if (list.length) setShopId(list[0].shopId || list[0].id);
    }).catch(() => {});
  }, []);

  const load = async () => {
    if (!shopId) return;
    try {
      const res = await api.admin.getCourses(Number(shopId));
      setCourses(res.data?.data || res.data || []);
    } catch (e) { /* ignore */ } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [shopId]);

  const resetForm = () => {
    setEditingId(null);
    setForm({ courseName: '', courseType: 'main', durations: [{ duration: 15, price: 0 }] });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload = {
        courseName: form.courseName,
        courseType: form.courseType,
        durations: form.durations.filter(d => d.duration > 0),
      };
      if (editingId) {
        await api.admin.updateCourse(Number(shopId), editingId, payload);
      } else {
        await api.admin.createCourse(Number(shopId), payload);
      }
      resetForm();
      load();
    } catch (e: any) { alert(e.message); }
  };

  const startEdit = (c: any) => {
    setEditingId(c.courseId);
    setForm({
      courseName: c.courseName,
      courseType: c.courseType,
      durations: (c.durations || []).length > 0
        ? (c.durations || []).map((d: any) => ({ duration: d.duration, price: d.price }))
        : [{ duration: 15, price: 0 }],
    });
  };

  const handleDelete = async (courseId: number) => {
    if (!confirm(t('Deactivate this course?'))) return;
    try {
      await api.admin.deleteCourse(Number(shopId), courseId);
      load();
    } catch (e: any) { alert(e.message); }
  };

  const addDurationRow = () => {
    setForm(f => ({ ...f, durations: [...f.durations, { duration: 15, price: 0 }] }));
  };

  const removeDurationRow = (i: number) => {
    setForm(f => ({ ...f, durations: f.durations.filter((_, idx) => idx !== i) }));
  };

  const updateDuration = (i: number, field: 'duration' | 'price', value: number) => {
    setForm(f => {
      const d = [...f.durations];
      d[i] = { ...d[i], [field]: value };
      return { ...f, durations: d };
    });
  };

  function formatPrice(p: number) {
    return p.toLocaleString() + ' VND';
  }

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 p-8">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-3xl font-bold text-espresso">{t("Courses")}</h1>
        </div>

        <div className="mb-4">
          <label className="text-sm text-ink-soft mr-2">{t("Shop:")}</label>
          <select value={shopId} onChange={e => setShopId(Number(e.target.value))} className="border rounded-lg px-3 py-2 text-sm">
            {shops.map((s: any) => <option key={s.shopId || s.id} value={s.shopId || s.id}>{s.shopName}</option>)}
          </select>
        </div>

        <form onSubmit={handleSubmit} className="bg-ivory rounded-xl shadow border border-line p-6 mb-6 space-y-4">
          <div className="flex items-center gap-3">
            <input placeholder={t("Course Name")} value={form.courseName} onChange={e => setForm({ ...form, courseName: e.target.value })} className="border rounded-lg px-3 py-2 text-sm flex-1" required />
            <select value={form.courseType} onChange={e => setForm({ ...form, courseType: e.target.value as 'main' | 'addon' })} className="border rounded-lg px-3 py-2 text-sm">
              <option value="main">{t("Main")}</option>
              <option value="addon">{t("Addon")}</option>
            </select>
            {editingId && (
              <button type="button" onClick={resetForm} className="text-xs text-ink-soft hover:underline">{t("Cancel")}</button>
            )}
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-espresso">{t("Durations & Prices")}</span>
              <button type="button" onClick={addDurationRow} className="text-xs bg-bronze text-white px-3 py-1 rounded hover:bg-bronze-deep">{t("+ Add")}</button>
            </div>
            {form.durations.map((d, i) => (
              <div key={i} className="flex items-center gap-2">
                <input type="number" placeholder={t("Min")} value={d.duration} onChange={e => updateDuration(i, 'duration', Number(e.target.value))} className="border rounded-lg px-3 py-2 text-sm w-24" min={0} required />
                <span className="text-sm text-ink-soft">{t("min")}</span>
                <input type="number" placeholder={t("Price")} value={d.price} onChange={e => updateDuration(i, 'price', Number(e.target.value))} className="border rounded-lg px-3 py-2 text-sm w-32" min={0} required />
                {form.durations.length > 1 && (
                  <button type="button" onClick={() => removeDurationRow(i)} className="text-xs text-booked-deep hover:underline">{t("Remove")}</button>
                )}
              </div>
            ))}
          </div>

          <button type="submit" className="bg-bronze text-white py-2.5 rounded-lg hover:bg-bronze-deep w-full">
            {t(editingId ? 'Update Course' : 'Create Course')}
          </button>
        </form>

        {loading ? <div className="text-ink-soft">{t("Loading...")}</div> : (
          <div className="space-y-4">
            {courses.filter((c: any) => c.status !== 'inactive').map((c: any) => (
              <div key={c.courseId} className="bg-ivory rounded-lg shadow border border-line p-4">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="font-semibold text-espresso">{c.courseName}</div>
                    <div className="text-xs text-ink-soft uppercase">{t(c.courseType)}</div>
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => startEdit(c)} className="text-xs bg-bronze-soft px-3 py-1 rounded hover:bg-line">{t("Edit")}</button>
                    <button onClick={() => handleDelete(c.courseId)} className="text-xs bg-booked-soft text-booked-deep px-3 py-1 rounded hover:bg-booked-soft">{t("Delete")}</button>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 mt-2">
                  {(c.durations || []).map((d: any, i: number) => (
                    <span key={i} className="bg-bronze-soft text-espresso text-xs px-2.5 py-1 rounded-full">
                      {d.duration} {t("min ·")} {formatPrice(d.price)}
                    </span>
                  ))}
                </div>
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
      <AdminCourses />
    </RequireAuth>
  );
}
