'use client';

import React, { useEffect, useState } from 'react';
import { AlertTriangle, Settings } from 'lucide-react';
import { extractApiError, getAdminSettings, updateAdminSetting } from '../lib/api';
import { useViewTransition } from './ViewTransitionProvider';

export default function AdminSettingsView({ isAdmin }: { isAdmin: boolean }) {
  const { trackActiveViewLoad } = useViewTransition();
  const [settingsList, setSettingsList] = useState<any[]>([]);
  const [settingEdits, setSettingEdits] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const loadSettings = async () => {
    setLoading(true);
    try {
      const s = await trackActiveViewLoad(getAdminSettings());
      const items = (s?.items || []).filter((it: any) => it.key !== 'review.approval_mode');
      setSettingsList(items);
      const map: Record<string, string> = {};
      items.forEach((it: any) => {
        map[it.key] = typeof it.value === 'string' ? it.value : JSON.stringify(it.value);
      });
      setSettingEdits(map);
    } catch (e: any) {
      setErr(extractApiError(e, 'Không tải được danh sách tham số cấu hình hệ thống'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      loadSettings();
    }
  }, [isAdmin]);

  const handleUpdateSetting = async (key: string) => {
    setMsg(null);
    setErr(null);
    setSavingKey(key);
    try {
      const raw = settingEdits[key] ?? '';
      let parsed: any = raw;
      try {
        parsed = JSON.parse(raw);
      } catch {
        parsed = raw;
      }
      await updateAdminSetting(key, parsed);
      setMsg(`Đã cập nhật cấu hình ${key}.`);
      await loadSettings();
    } catch (e: any) {
      setErr(extractApiError(e, 'Cập nhật cấu hình không thành công'));
    } finally {
      setSavingKey(null);
    }
  };

  if (!isAdmin) {
    return (
      <div className="bg-surface border border-line rounded-xl p-8 text-center space-y-3">
        <div className="inline-flex items-center justify-center w-11 h-11 rounded-full badge-medium">
          <AlertTriangle className="w-5 h-5" />
        </div>
        <h2 className="text-base font-bold text-ink">Khu vực giới hạn quyền Quản trị viên</h2>
        <p className="text-sm text-muted">
          Tài khoản học viên không được phép truy cập hoặc thay đổi cấu hình hệ thống.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {(err || msg) && (
        <div role="status" className="space-y-2">
          {err && (
            <div className="p-3.5 rounded-xl badge-hard text-sm flex items-center justify-between gap-3">
              <p>{err}</p>
              <button
                type="button"
                onClick={() => setErr(null)}
                className="btn-secondary px-3 min-h-8 rounded-md text-xs font-semibold shrink-0 whitespace-nowrap"
              >
                Đóng
              </button>
            </div>
          )}
          {msg && (
            <div className="p-3.5 rounded-xl badge-easy text-sm flex items-center justify-between gap-3">
              <p>{msg}</p>
              <button
                type="button"
                onClick={() => setMsg(null)}
                className="btn-secondary px-3 min-h-8 rounded-md text-xs font-semibold shrink-0 whitespace-nowrap"
              >
                Đóng
              </button>
            </div>
          )}
        </div>
      )}

      <div className="bg-surface border border-line rounded-xl overflow-hidden">
        <div className="px-5 py-4 bg-soft border-b border-line flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Settings className="w-4 h-4 text-brand shrink-0" />
            <div>
              <h2 className="text-base font-bold text-ink">Tham số Cấu hình Hệ thống</h2>
              <p className="text-xs text-muted">
                Chỉ Quản trị viên được phép xem và điều chỉnh ngưỡng vận hành của SQLArena
              </p>
            </div>
          </div>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-muted">
            Đang tải tham số cấu hình hệ thống…
          </div>
        ) : settingsList.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted">
            Chưa có tham số cấu hình nào được khởi tạo.
          </div>
        ) : (
          <div className="divide-y divide-line">
            {settingsList.map((st: any) => (
              <div
                key={st.key}
                className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm"
              >
                <div className="min-w-0 flex-1">
                  <code className="font-mono text-ink font-bold">{st.key}</code>
                  {st.description && (
                    <div className="text-xs text-muted mt-0.5">{st.description}</div>
                  )}
                </div>
                <div className="flex items-center gap-2 shrink-0 w-full sm:w-auto">
                  <input
                    value={settingEdits[st.key] ?? ''}
                    disabled={st.mutable === false}
                    onChange={(e) =>
                      setSettingEdits((prev) => ({
                        ...prev,
                        [st.key]: e.target.value,
                      }))
                    }
                    className="px-3.5 min-h-10 rounded-lg bg-canvas border border-line text-sm text-ink flex-1 min-w-0 sm:flex-none sm:w-64 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
                  />
                  {st.mutable === false ? (
                    <span className="px-3 min-h-10 rounded-lg badge-neutral text-xs font-medium inline-flex items-center whitespace-nowrap">
                      Cố định
                    </span>
                  ) : (
                    <button
                      type="button"
                      data-solid-btn="true"
                      disabled={savingKey === st.key}
                      onClick={() => handleUpdateSetting(st.key)}
                      className="btn-primary px-4 min-h-10 rounded-lg text-sm font-semibold whitespace-nowrap disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand active:scale-[0.98]"
                    >
                      {savingKey === st.key ? 'Đang lưu…' : 'Lưu'}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
