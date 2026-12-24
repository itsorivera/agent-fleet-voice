from functools import lru_cache
from typing import Optional
import os
from azure.ai.projects.aio import AIProjectClient
from azure.identity.aio import DefaultAzureCredential
from src.adapter.agent.eleven_labs_voice_agent_adapter import ElevenLabsVoiceProviderAdapter
from src.core.ports.llm_provider_port import LLMProviderPort
from src.adapter.providers.llm.aws_bedrock_provder_adapter import AWSBedrockProviderAdapter
from src.core.ports.stm_port import STMProviderPort
from src.adapter.memory.postgres_stm_adapter import PostgresSTMAdapter
from src.core.ports.agent_port import AgentPort
from src.adapter.agent.langchain_agent_adapter import LangChainAgentAdapter
from src.core.ports.voice_client_port import VoiceClientFactory
from src.core.ports.voice_agent_port import VoiceAgentProviderPort
from src.adapter.agent.foundry_voice_agent_adapter import FoundryVoiceProviderAdapter
from src.adapter.providers.live_voice.foundry_voice_live_adapter import FoundryVoiceLiveAdapter
from adapter.tools.financial_tools import FINANCIAL_ANALYST_TOOLS

class DependenciesContainer:
    def __init__(self):
        self.llm_provider: Optional[LLMProviderPort] = None
        self.stm: Optional[STMProviderPort] = None
        self.agent_1: Optional[AgentPort] = None
        self._foundry_project_client: Optional[AIProjectClient] = None
        self._voice_providers: dict[str, VoiceAgentProviderPort] = {}

    def get_llm_provider(self) -> LLMProviderPort:
        if self.llm_provider is None:
            self.llm_provider = AWSBedrockProviderAdapter()
        return self.llm_provider
    
    def get_stm(self) -> STMProviderPort:
        if self.stm is None:
            self.stm = PostgresSTMAdapter()
        return self.stm
    
    async def get_agent_1(self) -> AgentPort:
        llm_provider = self.get_llm_provider()
        stm = self.get_stm()

        if self.agent_1 is None:
            self.agent_1 = LangChainAgentAdapter(
                agent_name="agent-financial-analyst",
                llm_provider=llm_provider,
                system_prompt=
                """Eres un agente que que ayudas con la evaluación de indicadores clave, ratios financieros y tendencias de desempeño.
                Los analistas realizan consultas complejas sobre múltiples periodos financieros y esperan obtener resultados rápidos, precisos y con costos controlados para apoyar la toma de decisiones de inversión.""",
                llm_id="us.anthropic.claude-sonnet-4-5-20250929-v1:0",
                stm_provider=stm,
                tools=FINANCIAL_ANALYST_TOOLS
            )
            await self.agent_1.create_agent()
        return self.agent_1

    def get_voice_provider(self, provider_type: str = "foundry") -> VoiceAgentProviderPort:
        """Resuelve el adaptador correspondiente: 'foundry' o 'elevenlabs'."""
        provider_key = provider_type.lower()

        if provider_key not in self._voice_providers:
            if provider_key == "foundry":
                endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT") or os.getenv("PROJECT_ENDPOINT")
                if not endpoint:
                    raise ValueError("Falta FOUNDRY_PROJECT_ENDPOINT en las variables de entorno.")
                self._voice_providers["foundry"] = FoundryVoiceProviderAdapter(endpoint=endpoint)

            elif provider_key == "elevenlabs":
                api_key = os.getenv("ELEVENLABS_API_KEY")
                if not api_key:
                    raise ValueError("Falta ELEVENLABS_API_KEY en las variables de entorno.")
                self._voice_providers["elevenlabs"] = ElevenLabsVoiceProviderAdapter(api_key=api_key)

            else:
                raise ValueError(f"Proveedor de voz no soportado: '{provider_type}'")

        return self._voice_providers[provider_key]
    

@lru_cache()
def get_dependencies_container() -> DependenciesContainer:
    return DependenciesContainer()

async def get_agent_1() -> AgentPort:
    dependecies = get_dependencies_container()
    return await dependecies.get_agent_1()

"""
def get_voice_client_factory() -> VoiceClientFactory:
    return get_dependencies_container().get_live_voice_factory()
"""

def get_voice_provider_resolver():
    """Retorna la función resolver para inyectarla en los endpoints."""
    return get_dependencies_container().get_voice_provider