"""示例目录/详情/随机示例的真实 ASGI 契约；不连接数据库。"""
from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app
from app.schemas.learning_example_out import ExampleDetail
from app.services.learning_examples.catalog import all_examples, example_payload


class TestLearningExamplesApi:
    def setup_method(self):
        app.dependency_overrides[get_current_user] = lambda: {"id": 1, "user_type": "student"}
        self.client = TestClient(app)

    def teardown_method(self):
        app.dependency_overrides.clear()

    def test_catalog_detail_and_random_example(self):
        catalog = self.client.get("/api/learning/examples")
        assert catalog.status_code == 200, catalog.text
        body = catalog.json()
        assert body["count"] == len(body["examples"]) > 0
        example_id = body["examples"][0]["example_id"]
        detail = self.client.get(f"/api/learning/examples/{example_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["example_id"] == example_id
        random = self.client.get("/api/learning/examples/random", params={
            "algorithm": "bfs", "capability": "demo", "seed": 1,
        })
        assert random.status_code == 200, random.text
        assert random.json()["algorithm"] == "bfs"
        assert self.client.get("/api/learning/examples/not-found").status_code == 404

    def test_every_example_fits_detail_model(self):
        for item in all_examples():
            ExampleDetail.model_validate(example_payload(item.id))
