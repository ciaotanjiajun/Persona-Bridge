use onebot::动作后端::动作后端;
use serde_json::json;

#[tokio::main]
async fn main() {
    let 后端 = 动作后端::新建("127.0.0.1:34501");
    let a = 后端.调("get_status", &json!({"a":1})).await;
    println!("get_status → {}", serde_json::to_string(&a).unwrap());
    let b = 后端.调("echo", &json!({"x":"你好"})).await;
    println!("echo → {}", serde_json::to_string(&b).unwrap());
}
