# CellGemma from R, through the web app running on this Mac.
#
# 1. Start the app:            ./start.sh
# 2. From the repository root: Rscript examples/r/cellgemma_client.R
#    or open this file in RStudio and run it line by line.
#
# Needs the curl and jsonlite packages:  install.packages(c("curl", "jsonlite"))
# No key or login: the app only answers requests made on this Mac.

library(curl)
library(jsonlite)

base <- Sys.getenv("CELLGEMMA_APP", "http://127.0.0.1:18792")

# ---------------------------------------------------------------- helpers
cg_handle <- function(timeout = 3600) {
  h <- new_handle()
  handle_setopt(h, timeout = timeout)
  h
}

cg_check <- function(resp) {
  body <- rawToChar(resp$content)
  if (resp$status_code >= 400) stop("CellGemma app returned HTTP ", resp$status_code, ": ", body, call. = FALSE)
  body
}

cg_get <- function(path) {
  resp <- tryCatch(curl_fetch_memory(paste0(base, path), handle = cg_handle()),
                   error = function(e) stop("No CellGemma app at ", base, ". Start it with ./start.sh", call. = FALSE))
  fromJSON(cg_check(resp))
}

cg_post_json <- function(path, body) {
  h <- cg_handle()
  handle_setheaders(h, "Content-Type" = "application/json")
  handle_setopt(h, post = TRUE, postfields = toJSON(body, auto_unbox = TRUE, null = "null"))
  fromJSON(cg_check(curl_fetch_memory(paste0(base, path), handle = h)))
}

# One prediction. `perturbation` is a list, for example
#   list(type = "knockdown", genes = list("MYC"))
#   list(type = "drug", name = "Panobinostat", smiles = "...", concentration = 0.5, unit = "uM")
cg_predict <- function(perturbation, decoder = "tahoe", cell = 0, replicates = 3,
                       max_new_tokens = 512, seed = NULL, readout = character(), top = 50) {
  cg_post_json("/v1/predict", list(
    perturbation = perturbation,
    control = list(decoder = decoder, bundled_cell = cell),
    sampling = list(replicates = replicates, max_new_tokens = max_new_tokens, seed = seed),
    readout_genes = as.list(readout),
    top = top
  ))
}

# Queue a screen from a CSV file. Returns the job id.
cg_submit_screen <- function(csv, name = "screen", decoder = "tahoe", cell = 0, replicates = 3,
                             max_new_tokens = 512, seed = NULL, readout = character()) {
  h <- cg_handle()
  fields <- list(file = form_file(csv, type = "text/csv"), name = name, decoder = decoder,
                 bundled_cell = as.character(cell), replicates = as.character(replicates),
                 max_new_tokens = as.character(max_new_tokens),
                 readout_genes = paste(readout, collapse = " "))
  if (!is.null(seed)) fields$seed <- as.character(seed)
  handle_setform(h, .list = fields)
  fromJSON(cg_check(curl_fetch_memory(paste0(base, "/v1/jobs/csv"), handle = h)))$id
}

# Wait for a screen to finish, printing progress. Returns the final job status.
cg_wait <- function(job_id, every = 30) {
  repeat {
    job <- cg_get(paste0("/v1/jobs/", job_id))
    cat(sprintf("  %s: %d/%d\n", job$status, job$n_done, job$n_total))
    if (!job$status %in% c("queued", "running")) return(job)
    Sys.sleep(every)
  }
}

# A finished screen's summary table as a data frame.
cg_summary <- function(job_id) {
  resp <- curl_fetch_memory(paste0(base, "/v1/jobs/", job_id, "/files/summary.csv"), handle = cg_handle())
  read.csv(text = cg_check(resp), check.names = FALSE)
}

# ------------------------------------------------------------------- demo
info <- cg_get("/v1/info")
cat("Connected to", base, ":", info$model, "(", info$mlx_model, ")\n")

# 1. MYC knockdown in K562 cells, following two readout genes.
res <- cg_predict(list(type = "knockdown", genes = list("MYC")), decoder = "k562",
                  replicates = 3, seed = 42, readout = c("GYPB", "NPM1"))
top <- res$top_genes
cat("\n", res$perturbation$label, "- replicate overlap", res$replicate_overlap_top50, "\n")
print(head(top[order(-abs(top$mean_lfc)), c("direction", "gene", "frequency", "mean_lfc", "mean_residual")], 15),
      row.names = FALSE)
str(res$readouts)

# 2. Plot the strongest changes: up-regulated in red, down-regulated in blue.
show <- head(top[order(-abs(top$mean_lfc)), ], 20)
show <- show[order(show$mean_lfc), ]
dir.create("results", showWarnings = FALSE)
png("results/cellgemma_myc_knockdown.png", width = 900, height = 700, res = 130)
par(mar = c(4, 7, 3, 1))
barplot(show$mean_lfc, names.arg = show$gene, horiz = TRUE, las = 1, border = NA,
        col = ifelse(show$direction == "up", "#C2452D", "#2B6CB0"),
        xlab = "predicted log-fold change (mean of replicates)", main = res$perturbation$label)
invisible(dev.off())
cat("Saved results/cellgemma_myc_knockdown.png\n")

# 3. A dose-response screen, queued in the app. Run from the repository root so the path resolves.
#    256 tokens per sample keeps this demo to a few minutes. Use 1,024 or more for real work.
job_id <- cg_submit_screen("examples/screens/dose_response_example.csv", name = "dose-response-from-R",
                           decoder = "tahoe", replicates = 3, max_new_tokens = 256, seed = 1, readout = "MDM2")
cat("\nSubmitted", job_id, "\n")
job <- cg_wait(job_id)
if (job$status == "completed") {
  summary <- cg_summary(job_id)
  print(summary[, c("id", "MDM2_mean_lfc", "MDM2_mean_residual", "MDM2_frac_up", "MDM2_frac_down", "MDM2_z")],
        row.names = FALSE)
} else {
  cat("Job ended:", job$error, "\n")
}
