"""Writes tests/fixtures/oracle/*.json with Oracle's own SDK (pyagentspec), so import is tested on real Agent Spec."""
import sys, pathlib
from pyagentspec import Agent, Property, AgentSpecSerializer, A2AAgent, A2AConnectionConfig
from pyagentspec.swarm import Swarm
from pyagentspec.llms import OpenAiConfig, OllamaConfig
from pyagentspec.tools import ServerTool, RemoteTool
from pyagentspec.mcp import MCPTool, StdioTransport
from pyagentspec.flows.flow import Flow
from pyagentspec.flows.nodes import StartNode, EndNode, AgentNode, ToolNode, InputMessageNode
from pyagentspec.flows.edges import ControlFlowEdge, DataFlowEdge
out = pathlib.Path(sys.argv[1])
topic = Property(json_schema={"title": "topic", "type": "string"})
summary = Property(json_schema={"title": "summary", "type": "string"})
papers = Property(json_schema={"title": "papers", "type": "array", "items": {"type": "object"}})
llm = OpenAiConfig(name="gpt", model_id="gpt-4o-mini")
local = OllamaConfig(name="local", model_id="llama3.2", url="http://localhost:11434")
search = MCPTool(name="search_papers", description="Search arXiv", client_transport=StdioTransport(name="arxiv", command="uvx", args=["arxiv-mcp-server"]), inputs=[Property(json_schema={"title": "query", "type": "string"})])
save = ServerTool(name="save_note", description="Save a note", inputs=[Property(json_schema={"title": "text", "type": "string"})], requires_confirmation=True)
weather = RemoteTool(name="weather", description="Weather for a city", url="https://api.example.com/weather?q={{city}}", http_method="GET", inputs=[Property(json_schema={"title": "city", "type": "string"})])
writer = Agent(name="writer", description="Writes summaries", llm_config=llm, system_prompt="Summarise the papers on {{topic}}.", tools=[save], inputs=[topic], outputs=[summary])
researcher = Agent(name="researcher", description="Finds papers", llm_config=local, system_prompt="Find papers about {{topic}}.", tools=[search, weather], inputs=[topic], outputs=[papers])
remote = A2AAgent(name="reviewer", agent_url="https://review.example.com", connection_config=A2AConnectionConfig(name="rc"))
team = Swarm(name="team", first_agent=researcher, relationships=[(researcher, writer), (writer, remote)])
start = StartNode(name="start", inputs=[topic])
r = AgentNode(name="research", agent=researcher, inputs=[topic], outputs=[papers])
ask = InputMessageNode(name="check", message="Are these papers right?")
w = AgentNode(name="write", agent=writer, inputs=[topic], outputs=[summary])
note = ToolNode(name="save", tool=save, inputs=[Property(json_schema={"title": "text", "type": "string"})])
end = EndNode(name="end", outputs=[summary])
nodes = [start, r, ask, w, note, end]
cf = [ControlFlowEdge(name=f"c{i}", from_node=a, to_node=b) for i, (a, b) in enumerate(zip(nodes, nodes[1:]))]
df = [DataFlowEdge(name="d1", source_node=start, source_output="topic", destination_node=r, destination_input="topic"),
      DataFlowEdge(name="d2", source_node=start, source_output="topic", destination_node=w, destination_input="topic"),
      DataFlowEdge(name="d3", source_node=w, source_output="summary", destination_node=note, destination_input="text"),
      DataFlowEdge(name="d4", source_node=w, source_output="summary", destination_node=end, destination_input="summary")]
flow = Flow(name="research-flow", start_node=start, nodes=nodes, control_flow_connections=cf, data_flow_connections=df, inputs=[topic], outputs=[summary])
ser = AgentSpecSerializer()
(out / "team.json").write_text(ser.to_json(team, indent=2) + "\n")
(out / "research-flow.json").write_text(ser.to_json(flow, indent=2) + "\n")
