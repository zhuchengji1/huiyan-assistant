import json
import os
from pathlib import Path

class Settings:
    def __init__(self):
        self.storage_root = Path(os.getenv('HUIYAN_DATA_DIR', str(Path.home()/'.huiyan'))).resolve()
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self.database_url = os.getenv('HUIYAN_DATABASE_URL', 'sqlite:///' + str(self.storage_root / 'huiyan.sqlite3').replace('\\', '/'))
        self.redis_url = 'redis://127.0.0.1:16379/0'
        config = self.storage_root / 'model.json'
        self.model = json.loads(config.read_text(encoding='utf-8-sig')) if config.exists() else {}
        if os.getenv('HUIYAN_MODEL_API_KEY'):
            self.model={**self.model,'api_key':os.environ['HUIYAN_MODEL_API_KEY'],
                        'base_url':os.environ.get('HUIYAN_MODEL_BASE_URL','https://api.deepseek.com/v1'),
                        'model':os.environ.get('HUIYAN_MODEL','deepseek-chat')}
            if os.getenv('HUIYAN_VISION_MODEL'):self.model['vision_model']=os.environ['HUIYAN_VISION_MODEL']
        self.student_ids={value.strip() for value in os.environ.get('HUIYAN_STUDENT_IDS','').split(',') if value.strip()}
        self.origins={value.strip().rstrip('/') for value in os.environ.get('HUIYAN_ALLOWED_ORIGINS','').split(',') if value.strip()}
        retrieval=self.storage_root/'retrieval.json'
        self.retrieval=json.loads(retrieval.read_text(encoding='utf-8-sig')) if retrieval.exists() else {}
        rerank=self.storage_root/'rerank.json'
        self.rerank=json.loads(rerank.read_text(encoding='utf-8-sig')) if rerank.exists() else {'enabled':False}
        chat_policy=self.storage_root/'chat-policy.json'
        chat_options=json.loads(chat_policy.read_text(encoding='utf-8-sig')) if chat_policy.exists() else {}
        self.efficient_chat=chat_options.get('efficient_chat',False) is True
        self.combined_query_planning=chat_options.get('combined_query_planning',self.efficient_chat) is True
        self.compact_initial_check=chat_options.get('compact_initial_check',False) is True
        self.adaptive_chat=chat_options.get('adaptive_chat',False) is True
        self.selective_chat_checks=chat_options.get('selective_chat_checks',True) is True
        performance=self.storage_root/'performance.json'
        self.performance=json.loads(performance.read_text(encoding='utf-8-sig')) if performance.exists() else {}
        # Historical Zhishu import bridge is retired in the Huiyan product.
        # Old metadata/config files must not silently reconnect that pipeline.
        self.legacy_bridge_enabled=False
        policy=self.storage_root/'retrieval-policy.json'
        retrieval_options=json.loads(policy.read_text(encoding='utf-8-sig')) if policy.exists() else {}
        self.context_selection_enabled=retrieval_options.get('context_selection',True) is True
        self.evidence_query_planning=retrieval_options.get('evidence_query_planning',False) is True
        self.lexical_heading_boost=retrieval_options.get('lexical_heading_boost',False) is True
        self.direct_context_evidence=retrieval_options.get('direct_context_evidence',True) is True
        self.candidate_pool_check=chat_options.get('candidate_pool_check',True) is True
        self.facet_context_assembly=retrieval_options.get('facet_context_assembly',False) is True
        memory=self.storage_root/'memory.json'
        self.memory=json.loads(memory.read_text(encoding='utf-8-sig')) if memory.exists() else {}
        self.cors_origins = 'http://127.0.0.1:8790,http://localhost:8790'

settings = Settings()
