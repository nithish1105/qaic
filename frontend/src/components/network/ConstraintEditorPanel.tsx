"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import { Pencil, Plus, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import {
  apiClient,
  type LegalConstraintItem,
  type LegalConstraintCreate,
} from "@/lib/api";

interface ConstraintEditorPanelProps {
  constraints: LegalConstraintItem[];
  canEdit: boolean;
  onRefresh: () => Promise<void>;
}

export function ConstraintEditorPanel({
  constraints,
  canEdit,
  onRefresh,
}: ConstraintEditorPanelProps) {
  const t = useTranslations("networkUi");
  const portalT = useTranslations("portal");

  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [editValue, setEditValue] = React.useState<string>("");
  const [editUnit, setEditUnit] = React.useState<LegalConstraintCreate["unit"]>("m3/s");
  const [editSourceDoc, setEditSourceDoc] = React.useState<string>("");

  const [newCode, setNewCode] = React.useState("");
  const [newTitle, setNewTitle] = React.useState("");
  const [newType, setNewType] =
    React.useState<LegalConstraintCreate["constraint_type"]>("environmental_flow");
  const [newTargetType, setNewTargetType] =
    React.useState<LegalConstraintCreate["applies_to_type"]>("basin");
  const [newTargetId, setNewTargetId] = React.useState("KRISHNA");
  const [newValue, setNewValue] = React.useState("15");
  const [newUnit, setNewUnit] = React.useState<LegalConstraintCreate["unit"]>("m3/s");
  const [newSourceDoc, setNewSourceDoc] = React.useState("");
  const [err, setErr] = React.useState<string | null>(null);

  async function handleSaveEdit(c: LegalConstraintItem) {
    setErr(null);
    try {
      await apiClient.updateConstraint(c.id, {
        limit_value: Number(editValue),
        unit: editUnit,
        source_document: editSourceDoc.trim() || c.source_document,
      });
      setEditingId(null);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not update constraint.");
    }
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    try {
      await apiClient.createConstraint({
        code: newCode.trim(),
        title: newTitle.trim(),
        constraint_type: newType,
        applies_to_type: newTargetType,
        applies_to_id: newTargetId.trim(),
        limit_value: Number(newValue),
        unit: newUnit,
        period: "annual",
        source_document: newSourceDoc.trim(),
        source_quality: "verified",
        is_demo: false,
      });
      setNewCode("");
      setNewTitle("");
      setNewSourceDoc("");
      await onRefresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Could not create constraint.");
    }
  }

  async function handleDelete(id: string) {
    setErr(null);
    try {
      await apiClient.deleteConstraint(id);
      await onRefresh();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Could not delete constraint.");
    }
  }

  return (
    <div className="space-y-6">
      {!canEdit ? (
        <div className="rounded-md border border-[#8FD6E8]/20 bg-[#071A2C]/65 px-4 py-2.5 text-xs text-[#A5BED0]">
          Read-only view: only Water Administrators and Super Administrators may modify legal constraints.
        </div>
      ) : null}

      {err ? (
        <div role="alert" className="rounded-md border border-[#FFB454]/50 bg-[#FFB454]/15 p-3 text-xs text-[#FFD18C]">
          {err}
        </div>
      ) : null}

      <div className="space-y-3">
        {constraints.map((c) => (
          <GlassPanel key={c.id} className="p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono-tech text-[11px] text-[#2DE2E6]">{c.code}</span>
                  <span className="rounded border border-[#8FD6E8]/20 bg-[#04121F] px-2 py-0.5 font-mono-tech text-[10px] uppercase text-[#A5BED0]">
                    {c.constraint_type}
                  </span>
                  {c.is_demo ? (
                    <span className="rounded border border-[#FFB454]/40 bg-[#FFB454]/10 px-2 py-0.5 font-mono-tech text-[10px] text-[#FFB454]">
                      {portalT("demoBadge")}
                    </span>
                  ) : null}
                </div>
                <h4 className="mt-1 text-base font-medium text-[#ECF6FA]">{c.title}</h4>
                <p className="mt-1 font-mono-tech text-xs text-[#7BD389]">
                  {c.original_limit_value} {c.original_unit} (SI: {c.limit_value_si.toLocaleString()} base units) · {c.period}
                </p>
                <p className="mt-1 text-xs text-[#9BB4C7]">Source Document: {c.source_document}</p>
              </div>

              {canEdit ? (
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setEditingId(c.id);
                      setEditValue(String(c.original_limit_value));
                      setEditUnit(c.original_unit as LegalConstraintCreate["unit"]);
                      setEditSourceDoc(c.source_document);
                    }}
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Edit</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => handleDelete(c.id)}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-[#FFB454]" aria-hidden="true" />
                  </Button>
                </div>
              ) : null}
            </div>

            {editingId === c.id && canEdit ? (
              <div className="mt-4 grid gap-3 border-t border-[#8FD6E8]/15 pt-3 sm:grid-cols-4">
                <input
                  type="number"
                  step="0.01"
                  value={editValue}
                  onChange={(e) => setEditValue(e.target.value)}
                  className="rounded-md border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-xs text-[#ECF6FA]"
                />
                <select
                  value={editUnit}
                  onChange={(e) => setEditUnit(e.target.value as LegalConstraintCreate["unit"])}
                  className="rounded-md border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-xs text-[#ECF6FA]"
                >
                  <option value="m3/s">m³/s</option>
                  <option value="cusecs">cusecs</option>
                  <option value="tmc">TMC</option>
                  <option value="mcm">MCM</option>
                  <option value="m3">m³</option>
                </select>
                <input
                  type="text"
                  value={editSourceDoc}
                  onChange={(e) => setEditSourceDoc(e.target.value)}
                  className="rounded-md border border-[#8FD6E8]/25 bg-[#04121F] px-3 py-1.5 text-xs text-[#ECF6FA]"
                />
                <Button type="button" size="sm" variant="aqua" onClick={() => handleSaveEdit(c)}>
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Save (Audited)</span>
                </Button>
              </div>
            ) : null}
          </GlassPanel>
        ))}
      </div>

      {canEdit ? (
        <GlassPanel className="p-6">
          <h4 className="flex items-center gap-2 font-mono-tech text-xs uppercase tracking-[0.18em] text-[#2DE2E6]">
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>{t("addConstraintBtn")}</span>
          </h4>
          <form onSubmit={handleCreate} className="mt-4 grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              required
              placeholder="Code (e.g. KWDT-CLAUSE-4)"
              value={newCode}
              onChange={(e) => setNewCode(e.target.value)}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            />
            <input
              type="text"
              required
              placeholder="Constraint title"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA] sm:col-span-2"
            />
            <select
              value={newType}
              onChange={(e) =>
                setNewType(e.target.value as LegalConstraintCreate["constraint_type"])
              }
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            >
              <option value="environmental_flow">environmental_flow</option>
              <option value="tribunal_award">tribunal_award</option>
              <option value="agreement">agreement</option>
              <option value="drinking_water_reserve">drinking_water_reserve</option>
            </select>
            <select
              value={newTargetType}
              onChange={(e) =>
                setNewTargetType(e.target.value as LegalConstraintCreate["applies_to_type"])
              }
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            >
              <option value="basin">basin</option>
              <option value="reservoir">reservoir</option>
              <option value="transfer_link">transfer_link</option>
              <option value="edge">edge</option>
              <option value="node">node</option>
            </select>
            <input
              type="text"
              required
              placeholder="Target ID / Code"
              value={newTargetId}
              onChange={(e) => setNewTargetId(e.target.value)}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            />
            <input
              type="number"
              required
              step="0.01"
              value={newValue}
              onChange={(e) => setNewValue(e.target.value)}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            />
            <select
              value={newUnit}
              onChange={(e) => setNewUnit(e.target.value as LegalConstraintCreate["unit"])}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            >
              <option value="m3/s">m³/s</option>
              <option value="cusecs">cusecs</option>
              <option value="tmc">TMC</option>
              <option value="mcm">MCM</option>
            </select>
            <input
              type="text"
              required
              placeholder="Source Document Reference"
              value={newSourceDoc}
              onChange={(e) => setNewSourceDoc(e.target.value)}
              className="rounded-md border border-[#8FD6E8]/22 bg-[#04121F] px-3 py-2 text-xs text-[#ECF6FA]"
            />
            <div className="sm:col-span-3">
              <Button type="submit" variant="aqua" size="md">
                {t("addConstraintBtn")}
              </Button>
            </div>
          </form>
        </GlassPanel>
      ) : null}
    </div>
  );
}
