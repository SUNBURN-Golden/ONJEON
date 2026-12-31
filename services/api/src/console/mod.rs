pub fn disabled() -> crate::Reply {
    crate::error(404)
}

// The listener has no identity provider. The role/second-factor exercises run
// only in the offline fixture target. No test identity is accepted over HTTP.
#[cfg(test)]
mod fixture;
