import type { components } from "./api";

type Schemas = components["schemas"];

export type Health = Schemas["Health"];
export type ComponentHealth = Schemas["ComponentHealth"];
export type Capabilities = Schemas["Capabilities"];
export type Capability = Schemas["Capability"];
export type Conversation = Schemas["Conversation"];
export type ConversationPatch = Schemas["ConversationPatch"];
export type Run = Schemas["Run"];
export type RunStatus = Schemas["RunStatus"];
export type VoidEvent = Schemas["Event"];
export type EventType = Schemas["EventType"];
export type SubmitOut = Schemas["SubmitOut"];
export type MessageIn = Schemas["MessageIn"];
export type EventHead = Schemas["EventHead"];
export type StopOut = Schemas["StopOut"];
export type AuditRecord = Schemas["AuditRecord"];
export type Approval = Schemas["Approval"];
export type ApprovalStatus = Schemas["ApprovalStatus"];
export type ToolInfoOut = Schemas["ToolInfoOut"];
export type ToolPreviewOut = Schemas["ToolPreviewOut"];
export type ToolOutcomeOut = Schemas["ToolOutcomeOut"];
export type GreetingOut = Schemas["GreetingOut"];
export type VoiceStatusOut = Schemas["VoiceStatusOut"];
export type VoiceActionOut = Schemas["VoiceActionOut"];
export type CompanionOut = Schemas["CompanionOut"];
export type Preferences = Schemas["Preferences"];
export type NoticeTextOut = Schemas["NoticeTextOut"];
export type OverviewOut = Schemas["OverviewOut"];
export type ListenOut = Schemas["ListenOut"];
export type TurnOut = Schemas["TurnOut"];
export type FileOpenOut = Schemas["FileOpenOut"];
export type FileRevealOut = Schemas["FileRevealOut"];
export type FilePreviewOut = Schemas["FilePreviewOut"];
export type FileRenderOut = Schemas["FileRenderOut"];
export type ImageOut = Schemas["ImageOut"];
export type PicturesOut = Schemas["PicturesOut"];
export type PictureModelOut = Schemas["PictureModelOut"];
export type SuiteOut = Schemas["SuiteOut"];
export type ModelWarmOut = Schemas["ModelWarmOut"];
export type ModelWarmIn = Schemas["ModelWarmIn"];
export type ReadyOut = Schemas["ReadyOut"];
export type MemoryItem = Schemas["MemoryItem"];
export type MemoryGrant = Schemas["MemoryGrant"];
export type MemoryCreateIn = Schemas["MemoryCreateIn"];
export type MemoryPatchIn = Schemas["MemoryPatchIn"];
export type ModelCatalogOut = Schemas["ModelCatalogOut"];
export type AgentDefinition = Schemas["AgentDefinition"];
export type AgentRunRecord = Schemas["AgentRunRecord"];
export type AgentStatus = Schemas["AgentStatus"];
export type AgentLifecycle = Schemas["AgentLifecycle"];
export type AgentProposalIn = Schemas["AgentProposalIn"];
export type AgentTrioIn = Schemas["AgentTrioIn"];
export type AgentRunIn = Schemas["AgentRunIn"];
export type ProjectPlan = Schemas["ProjectPlan"];
export type ProjectRunRecord = Schemas["ProjectRunRecord"];
export type ProjectNodeState = Schemas["ProjectNodeState"];
export type EffectLedgerEntry = Schemas["EffectLedgerEntry"];
export type ProjectSchedule = Schemas["ProjectSchedule"];
export type ProjectScheduleIn = Schemas["ProjectScheduleIn"];
export type ToolDefinition = Schemas["ToolDefinition"];
export type ToolTestReport = Schemas["ToolTestReport"];
export type SkillDefinition = Schemas["SkillDefinition"];
export type ToolFactoryProposeIn = Schemas["ToolFactoryProposeIn"];
export type ToolFactoryProposeOut = Schemas["ToolFactoryProposeOut"];
export type ToolFactoryActivateIn = Schemas["ToolFactoryActivateIn"];
export type ToolFactoryRollbackIn = Schemas["ToolFactoryRollbackIn"];
export type ToolFactoryExecuteIn = Schemas["ToolFactoryExecuteIn"];

/** Frames sent by `WS /v1/events`. Not part of OpenAPI, which does not describe WebSockets. */
export type EventFrame =
  | { type: "event"; event: VoidEvent }
  | { type: "replay.complete"; seq: number };

export type { components, paths } from "./api";
