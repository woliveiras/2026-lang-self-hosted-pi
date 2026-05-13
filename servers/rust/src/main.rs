mod db;
mod handlers;

use axum::{
    routing::get,
    Router,
};
use std::env;

#[tokio::main]
async fn main() {
    let port = env::var("PORT").unwrap_or_else(|_| "8080".to_string());
    let addr = format!("0.0.0.0:{}", port);

    let pool = db::create_pool().await;

    let app = Router::new()
        .route("/items", get(handlers::list_items).post(handlers::create_item))
        .route("/items/{id}", get(handlers::get_item).put(handlers::update_item).delete(handlers::delete_item))
        .with_state(pool);

    eprintln!("listening on {}", addr);
    let listener = tokio::net::TcpListener::bind(&addr)
        .await
        .unwrap_or_else(|e| panic!("Failed to bind {}: {}", addr, e));

    axum::serve(listener, app)
        .await
        .expect("server error");
}
