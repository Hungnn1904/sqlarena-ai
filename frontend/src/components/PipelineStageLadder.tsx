'use client';

import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  RefreshCw,
  Wrench,
} from 'lucide-react';

export interface StageCatalogEntry {
  id: number;
  short: string;
  full: string;
  summary: string;
  substeps: { code: string; label: string }[];
}

export const PIPELINE_STAGE_CATALOG: StageCatalogEntry[] = [
  {
    id: 1,
    short: '1. Model A',
    full: 'Model A — Tổng hợp đề bài & Chữ ký logic',
    summary:
      'Model A chọn miền nghiệp vụ trên enterprise_db, đối chiếu các đề nguồn để tránh lặp ý tưởng và sinh đề bài tiếng Việt kèm cấu trúc Blueprint JSON.',
    substeps: [
      { code: '1.1', label: 'Nạp lược đồ bảng, cột vật lý & đồ thị khóa ngoại miền nghiệp vụ' },
      { code: '1.2', label: 'Khóa kỹ năng mục tiêu (S1–S6), độ khó & danh sách đề cần tránh trùng' },
      { code: '1.3', label: 'Sinh đề bài tiếng Việt, cột đầu ra tường minh & chữ ký logic JSON' },
    ],
  },
  {
    id: 2,
    short: '2. Validator',
    full: 'Validator — Kiểm tra Schema, Luật độ khó & Chống trùng',
    summary:
      'Bộ gác cổng tĩnh kiểm tra tính liên thông khóa ngoại giữa các bảng, xác thực tên cột vật lý và tính độ tương đồng TF-IDF với ngân hàng đề.',
    substeps: [
      { code: '2.1', label: 'Kiểm tra tính liên thông đồ thị khóa ngoại (BFS) & trần số bảng' },
      { code: '2.2', label: 'Đối chiếu sự tồn tại của bảng và cột bắt buộc trên enterprise_db' },
      { code: '2.3', label: 'Quét vector TF-IDF & chữ ký logic để phát hiện câu hỏi gần giống' },
    ],
  },
  {
    id: 3,
    short: '3. Model B',
    full: 'Model B — Giải mù độc lập & Thực thi Sandbox',
    summary:
      'Model B nhận riêng đề bài tiếng Việt (ẩn hoàn toàn gợi ý gốc), sinh nhiều mẫu SQL độc lập, quét AST chỉ-đọc và chạy thật trên PostgreSQL 17.',
    substeps: [
      { code: '3.1', label: 'Ẩn gợi ý gốc, đóng gói hợp đồng đề bài & luật truy vấn chỉ-đọc' },
      { code: '3.2', label: 'Sinh độc lập các mẫu lời giải SQL (Mẫu 1/3 → Mẫu 2/3 → Mẫu 3/3)' },
      { code: '3.3', label: 'Phân tích cây cú pháp AST chặn lệnh ghi/xóa & chạy trên PostgreSQL 17' },
    ],
  },
  {
    id: 4,
    short: '4. Đồng thuận',
    full: 'Đồng thuận — Đối chiếu kết quả & Sinh Test Case',
    summary:
      'Chuẩn hóa kiểu dữ liệu Decimal/thời gian, so khớp mã băm kết quả giữa các mẫu giải của Model B và đóng gói bộ Test Case chấm điểm.',
    substeps: [
      { code: '4.1', label: 'Chuẩn hóa kiểu số, ngày giờ & quy tắc so khớp thứ tự dòng' },
      { code: '4.2', label: 'So khớp mã băm kết quả (SHA-256) tính tỷ lệ đồng thuận giữa các mẫu' },
      { code: '4.3', label: 'Tạo bộ Test Case chuẩn & sinh biến thể Test Case biên ẩn' },
    ],
  },
  {
    id: 5,
    short: '5. Kiểm toán',
    full: 'Kiểm toán — Thẩm định ngữ nghĩa & Chốt trạng thái',
    summary:
      'Kiểm toán viên (Auditor) đối chiếu 6 tiêu chí ngữ nghĩa với yêu cầu tường minh của đề bài để tự động phê duyệt hoặc chuyển Giảng viên rà soát.',
    substeps: [
      { code: '5.1', label: 'Đối chiếu 6 tiêu chí ngữ nghĩa (cột đầu ra, điều kiện lọc, JOIN, NULL, ORDER BY)' },
      { code: '5.2', label: 'Tổng hợp Hồ sơ nghiệm thu kỹ thuật 5 khối kèm bẫy nghiệp vụ' },
      { code: '5.3', label: 'Chốt trạng thái: nâng lên kho Đã duyệt hoặc chuyển sang Cần duyệt' },
    ],
  },
];

function computeSubstepStates(
  stage: StageCatalogEntry,
  currentStep: number,
  isRunning: boolean,
  samplesDone: number,
  samplesTotal: number
): ('done' | 'active' | 'pending')[] {
  if (currentStep > stage.id || (!isRunning && currentStep >= stage.id)) {
    return ['done', 'done', 'done'];
  }
  if (currentStep < stage.id) {
    return ['pending', 'pending', 'pending'];
  }
  if (stage.id === 3) {
    if (samplesDone === 0) return ['done', 'active', 'pending'];
    if (samplesDone < samplesTotal) return ['done', 'active', 'active'];
    return ['done', 'done', 'active'];
  }
  return ['done', 'active', 'pending'];
}

export function JobActivePipelineBanner({
  job,
  elapsedSec,
  activeModel,
}: {
  job: any;
  elapsedSec: number;
  activeModel?: string | null;
}) {
  if (!job) return null;
  const isFailed = job.status === 'failed';
  const isRunning = job.status === 'running' || job.status === 'queued';
  if (!isRunning && !isFailed) return null;

  const created = Number(job.created_count ?? 0);
  const requested = Math.max(1, Number(job.requested_count ?? 1));
  const activeStage = PIPELINE_STAGE_CATALOG[0];
  const subStepIdx = elapsedSec < 3 ? 0 : elapsedSec < 6 ? 1 : 2;
  const jobPct = Math.min(95, Math.round(((created + 0.35) / requested) * 100));

  return (
    <div className="px-4 py-3.5 bg-canvas border-b border-line space-y-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold text-ink tabular-nums">
          {isFailed
            ? `Đợt sinh đề #${job.job_id} dừng do sự cố (${created}/${requested} câu)`
            : `Đang thực thi Đợt #${job.job_id}: đang sinh câu ${Math.min(created + 1, requested)}/${requested}`}
        </span>
        <div className="flex flex-wrap items-center gap-1.5 tabular-nums">
          {activeModel && (
            <span className="badge-neutral px-2 py-0.5 rounded font-semibold inline-flex items-center gap-1">
              <Cpu className="w-3 h-3" />
              <span>{activeModel}</span>
            </span>
          )}
          {isRunning && (
            <span className="badge-info px-2 py-0.5 rounded font-semibold inline-flex items-center gap-1">
              <Clock className="w-3 h-3" />
              <span>Đang chạy: {elapsedSec}s</span>
            </span>
          )}
        </div>
      </div>

      {isRunning && (
        <>
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[11px] text-text2 tabular-nums">
              <span className="font-semibold text-brand">{activeStage.full}</span>
              <span className="font-semibold">{jobPct}%</span>
            </div>
            <div className="w-full h-2 rounded-full bg-soft overflow-hidden border border-line">
              <div
                className="h-full bg-brand transition-colors duration-300"
                style={{ width: `${Math.max(12, jobPct)}%` }}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-1">
            {PIPELINE_STAGE_CATALOG.map((st) => (
              <div
                key={st.id}
                className={`px-2 py-1 rounded border text-[11px] font-semibold truncate ${
                  st.id === 1 ? 'badge-info border-transparent' : 'bg-surface border-line text-muted'
                }`}
              >
                {st.short}
              </div>
            ))}
          </div>

          <div className="p-2.5 rounded-lg bg-surface border border-line space-y-1.5">
            <p className="text-ink font-medium leading-relaxed">{activeStage.summary}</p>
            <div className="space-y-1 pt-0.5">
              {activeStage.substeps.map((sub, idx) => {
                const done = idx < subStepIdx;
                const active = idx === subStepIdx;
                return (
                  <div key={sub.code} className="flex items-center gap-2 text-[11px]">
                    {done ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-[var(--green)] shrink-0" />
                    ) : active ? (
                      <RefreshCw className="w-3.5 h-3.5 text-brand animate-spin shrink-0" />
                    ) : (
                      <span className="w-3.5 h-3.5 rounded-full border border-line inline-block shrink-0" />
                    )}
                    <span className={active ? 'font-semibold text-ink' : done ? 'text-text2' : 'text-muted'}>
                      <code className="font-mono mr-1">{sub.code}</code>
                      {sub.label}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}

      {job.error_message && (
        <div className="px-2.5 py-1.5 rounded-lg badge-hard font-medium flex items-center gap-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>{String(job.error_message)}</span>
        </div>
      )}
    </div>
  );
}

export function DraftPipelineRowProgress({ draft }: { draft: any }) {
  const lp = draft?.live_progress;
  const isRunning = Boolean(lp?.is_running);
  const currentStep = Number(lp?.step || 2);
  const [openDetails, setOpenDetails] = useState<boolean>(false);
  const [selectedStageId, setSelectedStageId] = useState<number | null>(null);

  if (!lp) return null;

  const isApproved = draft.status === 'approved';
  const isRejected = draft.status === 'rejected';
  const isNeedsHuman = draft.status === 'needs_human';
  const showLadder = isRunning || openDetails;
  const focusedId = selectedStageId ?? currentStep;
  const focusedStage =
    PIPELINE_STAGE_CATALOG.find((s) => s.id === focusedId) || PIPELINE_STAGE_CATALOG[currentStep - 1] || PIPELINE_STAGE_CATALOG[0];

  const samplesDone = Number(lp.samples_done ?? 0);
  const samplesTotal = Math.max(1, Number(lp.samples_total || 3));
  const pct = Number(
    lp.progress_pct ??
      (!isRunning && (isApproved || isNeedsHuman || isRejected) ? 100 : Math.min(95, currentStep * 18))
  );
  const subStates = computeSubstepStates(focusedStage, currentStep, isRunning, samplesDone, samplesTotal);

  return (
    <div className="pt-1.5 space-y-2">
      {/* Thang tiến độ tổng thể (0%..100%) */}
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] tabular-nums">
          <span className="font-semibold text-ink">{lp.step_label}</span>
          <div className="flex items-center gap-2">
            <span className="text-muted font-semibold">
              {isRunning ? `Tiến độ: ${pct}%` : `Hoàn tất 5/5 chặng (${pct}%)`}
            </span>
            {!isRunning && (
              <button
                type="button"
                onClick={() => setOpenDetails((prev) => !prev)}
                className="btn-secondary px-2 min-h-6 rounded text-[11px] font-semibold inline-flex items-center gap-1 whitespace-nowrap"
              >
                <span>{openDetails ? 'Thu gọn bước' : 'Chi tiết các bước'}</span>
                {openDetails ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
              </button>
            )}
          </div>
        </div>

        <div className="w-full h-2 rounded-full bg-soft overflow-hidden border border-line">
          <div
            className={`h-full transition-colors duration-300 ${
              isRejected
                ? 'bg-[var(--danger)]'
                : isNeedsHuman && !isRunning
                  ? 'bg-copper'
                  : isApproved && !isRunning
                    ? 'bg-[var(--green)]'
                    : 'bg-brand'
            }`}
            style={{ width: `${Math.max(8, Math.min(100, pct))}%` }}
          />
        </div>
      </div>

      {/* 5 Chặng Pipeline (bấm vào từng chặng để xem bước con của chặng đó) */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-1">
        {PIPELINE_STAGE_CATALOG.map((st) => {
          const done = currentStep > st.id || (!isRunning && currentStep >= st.id && isApproved);
          const current = currentStep === st.id && (isRunning || !isApproved);
          const selected = showLadder && focusedStage.id === st.id;
          let cls = 'bg-canvas border-line text-muted hover:text-ink';
          if (done) {
            cls = 'badge-easy border-transparent';
          } else if (current) {
            if (isRejected) cls = 'badge-hard border-transparent';
            else if (isNeedsHuman) cls = 'badge-medium border-transparent';
            else cls = 'badge-info border-transparent';
          }
          return (
            <button
              key={st.id}
              type="button"
              title={st.full}
              onClick={() => {
                setSelectedStageId(st.id);
                if (!isRunning) setOpenDetails(true);
              }}
              className={`px-2 py-1 rounded border text-left text-[11px] font-semibold truncate whitespace-nowrap ${cls} ${
                selected ? 'ring-1 ring-brand' : ''
              }`}
            >
              {st.short}
            </button>
          );
        })}
      </div>

      {/* Dòng thông số tóm tắt thời gian thực */}
      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-text2 tabular-nums">
        <span>
          {lp.active_sample
            ? `Mẫu đang giải: ${lp.active_sample}/${samplesTotal}`
            : `Mẫu giải: ${samplesDone}/${samplesTotal}`}
        </span>
        {lp.active_model && (
          <>
            <span>·</span>
            <span className="inline-flex items-center gap-1 font-semibold text-ink">
              <Cpu className="w-3 h-3 text-brand" />
              <span>{lp.active_model}</span>
            </span>
          </>
        )}
        {lp.elapsed_seconds !== null && lp.elapsed_seconds !== undefined && (
          <>
            <span>·</span>
            <span>
              {isRunning ? `Đang chạy: ${lp.elapsed_seconds}s` : `Thời gian: ${lp.elapsed_seconds}s`}
            </span>
          </>
        )}
        {Number(lp.repair_round || 0) > 0 && (
          <span className="badge-medium px-1.5 py-0.5 rounded font-semibold inline-flex items-center gap-1">
            <Wrench className="w-3 h-3" />
            <span>
              {isRunning
                ? `Đang tự sửa SQL vòng ${lp.repair_round}/${lp.max_repair_rounds || 2}`
                : `Đã tự sửa vòng ${lp.repair_round}/${lp.max_repair_rounds || 2}`}
            </span>
          </span>
        )}
      </div>

      {/* Khung mở rộng: Diễn giải chi tiết chuyện gì đang xảy ra & danh sách bước con */}
      {showLadder && (
        <div className="p-3 rounded-lg bg-canvas border border-line space-y-2 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-ink">{focusedStage.full}</span>
            <span className="badge-neutral px-2 py-0.5 rounded text-[11px] font-semibold">
              Chặng {focusedStage.id}/5
            </span>
          </div>

          <p className="text-text2 leading-relaxed">
            {focusedStage.id === currentStep && lp.detail_message
              ? lp.detail_message
              : focusedStage.summary}
          </p>

          <div className="space-y-1 pt-0.5">
            {focusedStage.substeps.map((sub, idx) => {
              const st = subStates[idx] || 'pending';
              return (
                <div key={sub.code} className="flex items-start gap-2 text-[11px]">
                  {st === 'done' ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-[var(--green)] shrink-0 mt-0.5" />
                  ) : st === 'active' ? (
                    <RefreshCw className="w-3.5 h-3.5 text-brand animate-spin shrink-0 mt-0.5" />
                  ) : (
                    <span className="w-3.5 h-3.5 rounded-full border border-line inline-block shrink-0 mt-0.5" />
                  )}
                  <span
                    className={
                      st === 'active'
                        ? 'font-semibold text-ink'
                        : st === 'done'
                          ? 'text-text2'
                          : 'text-muted'
                    }
                  >
                    <code className="font-mono mr-1">{sub.code}</code>
                    {sub.label}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {lp.error_alert && (
        <div className="px-2.5 py-1.5 rounded-lg badge-hard text-[11px] font-semibold flex items-center gap-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>{lp.error_alert}</span>
        </div>
      )}
    </div>
  );
}
