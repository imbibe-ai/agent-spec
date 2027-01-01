"""Typed models for UAPS documents (v1alpha1)."""
from .agent import A2AHandoff, Agent, AgentSpecBody, InstructionsFile, InstructionsPrompt, InstructionsText, Permissions, ToolBinding
from .base import Document, Metadata, ModelConfig, SpecModel
from .deployment import Deployment, DeploymentSpecBody
from .eval_suite import Dataset, EvalSuite, EvalSuiteSpecBody, Metric, Threshold
from .pipeline import Pipeline, PipelineSpecBody
from .policy import Policy, PolicySpecBody, PolicyTools
from .project import McpServer, McpToolPolicy, Project, ProjectSpec
from .prompt import Prompt
from .skill import Skill, SkillFrontmatter
from .tool import Tool, ToolSpecBody
from .workflow import HumanStep, Step, Workflow, WorkflowSpecBody

#: kind -> model class
KIND_MODELS: dict[str, type[Document]] = {
    "Project": Project,
    "Agent": Agent,
    "Tool": Tool,
    "Workflow": Workflow,
    "EvalSuite": EvalSuite,
    "Policy": Policy,
    "Pipeline": Pipeline,
    "Deployment": Deployment,
}

__all__ = [
    "A2AHandoff", "Agent", "AgentSpecBody", "Dataset", "Document", "EvalSuite", "EvalSuiteSpecBody",
    "HumanStep", "InstructionsFile", "InstructionsPrompt", "InstructionsText", "KIND_MODELS", "McpServer",
    "Deployment", "DeploymentSpecBody", "McpToolPolicy", "Metadata", "Metric", "ModelConfig", "Permissions", "Pipeline", "PipelineSpecBody", "Policy", "PolicySpecBody", "PolicyTools", "Project", "ProjectSpec", "Prompt",
    "Skill", "SkillFrontmatter", "SpecModel", "Step", "Threshold", "Tool", "ToolBinding", "ToolSpecBody",
    "Workflow", "WorkflowSpecBody",
]
