use super::*;

pub(super) fn sha256(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

fn hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8] = b"0123456789abcdef";
    bytes
        .iter()
        .flat_map(|byte| {
            [
                DIGITS[(byte >> HEX_DIGIT_SHIFT) as usize] as char,
                DIGITS[(byte & HEX_DIGIT_MASK as u8) as usize] as char,
            ]
        })
        .collect()
}
