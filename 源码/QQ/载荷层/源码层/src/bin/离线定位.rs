//! 离线定位验证：拿 wrapper.node 文件直接跑定位逻辑，不碰真机 QQ。
//!
//! 用法：cargo run --release --bin 离线定位 -- <wrapper.node 路径> [版本说明]
//! 这是焊底线用的正式工具（不是临时脚本）：QQ 一升级就先拿新版 node 跑一遍，
//! 看发包/收包能不能解析出候选函数，再决定是否部署载荷。
fn main() {
    let mut 参数 = std::env::args().skip(1);
    let 路 = match 参数.next() {
        Some(p) => p,
        None => {
            eprintln!("用法: 离线定位 <wrapper.node 路径> [版本说明]");
            std::process::exit(2);
        }
    };
    let 版 = 参数.next().unwrap_or_default();
    let 镜像 = match std::fs::read(&路) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("读不了 {}: {}", 路, e);
            std::process::exit(1);
        }
    };
    println!("== 镜像 {} ({}) 大小 {} ==", 路, 版, 镜像.len());
    match qq_payload::anchor::离线定位(&镜像) {
        Ok(报) => print!("{}", 报),
        Err(e) => {
            println!("定位失败: {}", e);
            std::process::exit(1);
        }
    }
}
