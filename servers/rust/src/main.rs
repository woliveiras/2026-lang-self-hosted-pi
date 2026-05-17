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

    let mut app = Router::new()
        .route("/items", get(handlers::list_items).post(handlers::create_item))
        .route("/items/{id}", get(handlers::get_item).put(handlers::update_item).delete(handlers::delete_item));

    // Heap profiling endpoint: only registered when PROFILE_HEAP=1 so the
    // default benchmark routing table is unchanged.
    if env::var("PROFILE_HEAP").ok().as_deref() == Some("1") {
        app = app.route("/debug/heap", get(handlers::debug_heap));
        eprintln!("heap profiling enabled");
    }

    let app = app.with_state(pool);

    eprintln!("listening on {}", addr);
    let listener = tokio::net::TcpListener::bind(&addr)
        .await
        .unwrap_or_else(|e| panic!("Failed to bind {}: {}", addr, e));

    axum::serve(listener, app)
        .await
        .expect("server error");
}
