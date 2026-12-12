interface ErrorAlertProps {
  title?: string;
  message: string;
}

export function ErrorAlert({ title = "Request Error", message }: ErrorAlertProps) {
  return (
    <div className="alert alert-error" role="alert">
      <strong>{title}:</strong> {message}
    </div>
  );
}
